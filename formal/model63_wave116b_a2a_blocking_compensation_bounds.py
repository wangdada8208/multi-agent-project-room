"""Model 63 — Wave 116B A2A blocking-send, artifact, and SSE compensation bounds.

Grounding: ``backend/app/a2a/http_protocol.py`` keeps idempotent task creation
committed before best-effort push, polls terminal states outside the original
SQL transaction, redacts artifacts on XMTP/failed reads, bounds ListTasks scan
recovery, and compensates an SSE lease-bind failure with bounded cancellation
followed by a durable failed terminal state.  ``sse_session`` shields only the
bounded database cleanup window, never network sends.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from model63util import run_case_boundary

MODEL = "wave116b-a2a-blocking-artifact-compensation-boundary"
CASES = (
    "blocking-deadline",
    "blocking-no-transaction",
    "caller-disconnect",
    "terminal-completed",
    "timeout-nonterminal",
    "push-failure",
    "push-log-redaction",
    "idempotent-replay",
    "get-xmtp-artifacts",
    "get-failed-artifacts",
    "get-hub-active-artifacts",
    "cancel-noncanceled",
    "cancel-terminal-conflict",
    "compensation-retry-bound",
    "compensation-terminal-failure",
    "compensation-frame-commit-order",
    "compensation-log-redaction",
    "sse-shield-scope",
    "sse-close-timeout",
    "list-xmtp-artifacts",
    "list-failed-artifacts",
    "scan-limit-probe",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    monotonic: bool = True
    bounded: bool = True
    deadline_seconds: float = 60.0
    transaction_open: bool = False
    persisted: bool = True
    error: str = ""
    error_has_task_id: bool = False
    polls: int = 0
    terminal_observed: bool = False
    returned_state: str = ""
    committed: bool = True
    send_error: bool = False
    broadcast_attempts: int = 0
    delivery_queued: bool = True
    log_includes_payload: bool = False
    log_includes_type: bool = True
    frame_broadcasts: int = 0
    artifacts_present: bool = False
    transport: str = ""
    status: str = ""
    cancel_frames: int = 0
    cancel_committed: bool = False
    raises_not_cancelable: bool = False
    compensation_attempts: int = 0
    marked_failed: bool = False
    broadcast_before_commit: bool = False
    close_shielded: bool = True
    network_send_shielded: bool = False
    close_timeout_seconds: float = 1.0
    session_closed: bool = True
    page_probe: bool = False
    next_token_valid: bool = False
    scan_bounded: bool = True
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "blocking-deadline":
        bad = mutation == "wall-clock-blocking-deadline"
        events.append("deadline-uses-time-monotonic-plus-sixty-seconds" if not bad else "mutation-wall-clock-deadline")
        base.update(monotonic=not bad, bounded=True, deadline_seconds=60.0, error="blocking-limit")
    elif case == "blocking-no-transaction":
        bad = mutation == "hold-transaction-while-blocking"
        events.append("poll-after-original-sql-session-closed" if not bad else "mutation-holds-transaction-open")
        base.update(transaction_open=bad, polls=2)
    elif case == "caller-disconnect":
        bad = mutation == "ignore-caller-disconnect"
        events.append("disconnect-raises-internal-error-and-keeps-durable-task" if not bad else "mutation-keeps-polling-disconnected-caller")
        base.update(error="" if bad else "caller-disconnected", persisted=True, polls=8 if bad else 0)
    elif case == "terminal-completed":
        bad = mutation == "ignore-terminal-state"
        events.append("terminal-state-returns-from-blocking-wait" if not bad else "mutation-terminal-state-keeps-polling")
        base.update(
            terminal_observed=True,
            returned_state="" if bad else "completed",
            error="blocking-limit" if bad else "",
            polls=240 if bad else 1,
        )
    elif case == "timeout-nonterminal":
        bad = mutation == "return-nonterminal-after-deadline"
        events.append("deadline-expiry-raises-with-task-id" if not bad else "mutation-returns-still-running-task-after-deadline")
        base.update(
            terminal_observed=False,
            error="" if bad else "blocking-limit",
            error_has_task_id=not bad,
            returned_state="working" if bad else "",
        )
    elif case == "push-failure":
        bad = mutation == "push-failure-fails-send"
        events.append("push-failure-is-best-effort-after-commit" if not bad else "mutation-push-failure-fails-durable-send")
        base.update(committed=True, send_error=bad, delivery_queued=True, broadcast_attempts=1)
    elif case == "push-log-redaction":
        bad = mutation == "log-payload-on-push-failure"
        events.append("push-warning-logs-only-exception-class" if not bad else "mutation-logs-message-payload")
        base.update(log_includes_payload=bad, log_includes_type=True)
    elif case == "idempotent-replay":
        bad = mutation == "rebroadcast-idempotent-replay"
        events.append("adopted-idempotent-task-has-no-new-offer-frame" if not bad else "mutation-rebroadcasts-adopted-task")
        base.update(frame_broadcasts=1 if bad else 0, committed=True, delivery_queued=True)
    elif case == "get-xmtp-artifacts":
        bad = mutation == "expose-xmtp-get-artifacts"
        events.append("xmtp-task-detail-clears-artifacts" if not bad else "mutation-xmtp-task-detail-keeps-artifacts")
        base.update(transport="xmtp", status="completed", artifacts_present=bad)
    elif case == "get-failed-artifacts":
        bad = mutation == "expose-failed-get-artifacts"
        events.append("failed-task-detail-clears-artifacts" if not bad else "mutation-failed-task-detail-keeps-artifacts")
        base.update(transport="hub", status="failed", artifacts_present=bad)
    elif case == "get-hub-active-artifacts":
        bad = mutation == "clear-hub-active-artifacts"
        events.append("hub-active-task-detail-keeps-artifacts" if not bad else "mutation-hub-active-artifacts-cleared")
        base.update(transport="hub", status="working", artifacts_present=not bad)
    elif case == "cancel-noncanceled":
        bad = mutation == "broadcast-cancel-for-noncanceled"
        events.append("cancel-frames-only-when-task-canceled" if not bad else "mutation-broadcasts-cancel-for-completed-task")
        base.update(status="completed", cancel_frames=1 if bad else 0, cancel_committed=True)
    elif case == "cancel-terminal-conflict":
        bad = mutation == "swallow-cancel-terminal-conflict"
        events.append("already-terminal-cancel-raises-not-cancelable" if not bad else "mutation-terminal-cancel-looks-successful")
        base.update(status="completed", cancel_committed=True, raises_not_cancelable=not bad)
    elif case == "compensation-retry-bound":
        bad = mutation == "unbounded-compensation-retries"
        attempts = 3 if bad else 2
        events.append("compensation-cancels-at-most-two-times" if not bad else "mutation-compensation-retries-forever")
        base.update(compensation_attempts=attempts, bounded=not bad)
    elif case == "compensation-terminal-failure":
        bad = mutation == "compensation-never-marks-failed"
        events.append("exhausted-compensation-marks-task-failed" if not bad else "mutation-exhausted-compensation-leaves-live-task")
        base.update(compensation_attempts=2, marked_failed=not bad, status="failed" if not bad else "working")
    elif case == "compensation-frame-commit-order":
        bad = mutation == "compensation-broadcast-before-commit"
        events.append("cancel-frames-broadcast-only-after-commit" if not bad else "mutation-broadcasts-cancel-before-commit")
        base.update(cancel_committed=True, cancel_frames=1, broadcast_before_commit=bad)
    elif case == "compensation-log-redaction":
        bad = mutation == "compensation-logs-payload"
        events.append("compensation-warning-logs-only-exception-class" if not bad else "mutation-compensation-logs-payload")
        base.update(log_includes_payload=bad, log_includes_type=True)
    elif case == "sse-shield-scope":
        bad = mutation == "shield-network-send"
        events.append("shield-only-bounded-sql-session-cleanup" if not bad else "mutation-shields-network-send")
        base.update(close_shielded=True, network_send_shielded=bad)
    elif case == "sse-close-timeout":
        bad = mutation == "unbounded-session-close"
        events.append("async-session-close-has-one-second-hard-budget" if not bad else "mutation-session-close-can-wait-forever")
        base.update(close_timeout_seconds=0.0 if bad else 1.0, session_closed=not bad)
    elif case == "list-xmtp-artifacts":
        bad = mutation == "expose-xmtp-list-artifacts"
        events.append("xmtp-list-row-clears-artifacts" if not bad else "mutation-xmtp-list-row-keeps-artifacts")
        base.update(transport="xmtp", status="completed", artifacts_present=bad)
    elif case == "list-failed-artifacts":
        bad = mutation == "expose-failed-list-artifacts"
        events.append("failed-list-row-clears-artifacts" if not bad else "mutation-failed-list-row-keeps-artifacts")
        base.update(transport="hub", status="failed", artifacts_present=bad)
    elif case == "scan-limit-probe":
        bad = mutation == "scan-limit-skips-more-probe"
        events.append("scan-limit-probes-one-more-row-before-next-token" if not bad else "mutation-scan-limit-invents-next-token")
        base.update(scan_bounded=True, page_probe=not bad, next_token_valid=not bad)
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"wave116b[{s.case}, out={s.outcome}, err={s.error or '-'}, polls={s.polls}, artifacts={s.artifacts_present}]"


def blocking_deadline_is_monotonic_and_capped(s: S) -> bool:
    return not s.terminal or s.case != "blocking-deadline" or (s.monotonic and s.bounded and s.deadline_seconds == 60.0)


def blocking_wait_releases_the_original_sql_transaction(s: S) -> bool:
    return not s.terminal or s.case != "blocking-no-transaction" or not s.transaction_open


def caller_disconnect_raises_without_losing_the_persisted_task(s: S) -> bool:
    return not s.terminal or s.case != "caller-disconnect" or (s.error == "caller-disconnected" and s.persisted)


def terminal_task_state_stops_the_blocking_poll(s: S) -> bool:
    return not s.terminal or s.case != "terminal-completed" or (s.returned_state == "completed" and s.error == "" and s.polls == 1)


def blocking_timeout_raises_with_task_id_instead_of_returning_nonterminal(s: S) -> bool:
    return not s.terminal or s.case != "timeout-nonterminal" or (s.error == "blocking-limit" and s.error_has_task_id and not s.returned_state)


def push_failure_never_turns_a_committed_send_into_an_error(s: S) -> bool:
    return not s.terminal or s.case != "push-failure" or (s.committed and s.delivery_queued and not s.send_error)


def push_failure_logging_contains_exception_type_but_no_payload(s: S) -> bool:
    return not s.terminal or s.case != "push-log-redaction" or (s.log_includes_type and not s.log_includes_payload)


def idempotent_task_adoption_broadcasts_no_duplicate_offer(s: S) -> bool:
    return not s.terminal or s.case != "idempotent-replay" or s.frame_broadcasts == 0


def xmtp_get_task_never_returns_artifacts(s: S) -> bool:
    return not s.terminal or s.case != "get-xmtp-artifacts" or not s.artifacts_present


def failed_get_task_never_returns_artifacts(s: S) -> bool:
    return not s.terminal or s.case != "get-failed-artifacts" or not s.artifacts_present


def active_hub_get_task_preserves_positive_control_artifacts(s: S) -> bool:
    return not s.terminal or s.case != "get-hub-active-artifacts" or s.artifacts_present


def noncanceled_cancel_commits_without_cancel_frames(s: S) -> bool:
    return not s.terminal or s.case != "cancel-noncanceled" or (s.cancel_committed and s.cancel_frames == 0)


def terminal_cancel_conflict_is_not_silently_successful(s: S) -> bool:
    return not s.terminal or s.case != "cancel-terminal-conflict" or s.raises_not_cancelable


def compensation_retry_count_is_bounded(s: S) -> bool:
    return not s.terminal or s.case != "compensation-retry-bound" or (s.bounded and s.compensation_attempts == 2)


def exhausted_compensation_marks_the_task_failed(s: S) -> bool:
    return not s.terminal or s.case != "compensation-terminal-failure" or (s.marked_failed and s.status == "failed")


def compensation_frames_follow_the_cancel_commit(s: S) -> bool:
    return not s.terminal or s.case != "compensation-frame-commit-order" or (s.cancel_committed and not s.broadcast_before_commit)


def compensation_logging_contains_exception_type_but_no_payload(s: S) -> bool:
    return not s.terminal or s.case != "compensation-log-redaction" or (s.log_includes_type and not s.log_includes_payload)


def sse_cleanup_shield_never_covers_network_sends(s: S) -> bool:
    return not s.terminal or s.case != "sse-shield-scope" or (s.close_shielded and not s.network_send_shielded)


def sse_async_session_close_has_a_hard_one_second_budget(s: S) -> bool:
    return not s.terminal or s.case != "sse-close-timeout" or (s.close_timeout_seconds == 1.0 and s.session_closed)


def xmtp_list_rows_never_return_artifacts(s: S) -> bool:
    return not s.terminal or s.case != "list-xmtp-artifacts" or not s.artifacts_present


def failed_list_rows_never_return_artifacts(s: S) -> bool:
    return not s.terminal or s.case != "list-failed-artifacts" or not s.artifacts_present


def scan_limit_requires_a_real_extra_row_before_a_next_token(s: S) -> bool:
    return not s.terminal or s.case != "scan-limit-probe" or (s.scan_bounded and s.page_probe and s.next_token_valid)


SPECS = (
    ("the blocking deadline is monotonic and capped", blocking_deadline_is_monotonic_and_capped),
    ("blocking wait releases the original SQL transaction", blocking_wait_releases_the_original_sql_transaction),
    ("caller disconnect raises without losing the persisted task", caller_disconnect_raises_without_losing_the_persisted_task),
    ("a terminal task state stops the blocking poll", terminal_task_state_stops_the_blocking_poll),
    ("blocking timeout raises with the task id instead of returning nonterminal", blocking_timeout_raises_with_task_id_instead_of_returning_nonterminal),
    ("push failure never turns a committed send into an error", push_failure_never_turns_a_committed_send_into_an_error),
    ("push failure logging contains exception type but no payload", push_failure_logging_contains_exception_type_but_no_payload),
    ("idempotent task adoption broadcasts no duplicate offer", idempotent_task_adoption_broadcasts_no_duplicate_offer),
    ("XMTP GetTask never returns artifacts", xmtp_get_task_never_returns_artifacts),
    ("failed GetTask never returns artifacts", failed_get_task_never_returns_artifacts),
    ("active Hub GetTask preserves positive-control artifacts", active_hub_get_task_preserves_positive_control_artifacts),
    ("a noncanceled cancel commits without cancel frames", noncanceled_cancel_commits_without_cancel_frames),
    ("terminal cancel conflict is not silently successful", terminal_cancel_conflict_is_not_silently_successful),
    ("compensation retry count is bounded", compensation_retry_count_is_bounded),
    ("exhausted compensation marks the task failed", exhausted_compensation_marks_the_task_failed),
    ("compensation frames follow the cancel commit", compensation_frames_follow_the_cancel_commit),
    ("compensation logging contains exception type but no payload", compensation_logging_contains_exception_type_but_no_payload),
    ("the SSE cleanup shield never covers network sends", sse_cleanup_shield_never_covers_network_sends),
    ("SSE async-session close has a hard one-second budget", sse_async_session_close_has_a_hard_one_second_budget),
    ("XMTP list rows never return artifacts", xmtp_list_rows_never_return_artifacts),
    ("failed list rows never return artifacts", failed_list_rows_never_return_artifacts),
    ("the scan limit requires a real extra row before a next token", scan_limit_requires_a_real_extra_row_before_a_next_token),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("wall-clock-blocking-deadline", "mutation using wall-clock time can extend the blocking wait across clock rewinds", blocking_deadline_is_monotonic_and_capped),
        ("hold-transaction-while-blocking", "mutation holding the original SQL transaction turns a wait into a database-pinning retry loop", blocking_wait_releases_the_original_sql_transaction),
        ("ignore-caller-disconnect", "mutation ignoring disconnect wastes polling work and hides the caller-facing terminal error", caller_disconnect_raises_without_losing_the_persisted_task),
        ("ignore-terminal-state", "mutation ignoring terminal states keeps polling until a spurious timeout", terminal_task_state_stops_the_blocking_poll),
        ("return-nonterminal-after-deadline", "mutation returning a still-running task after the deadline violates the bounded blocking contract", blocking_timeout_raises_with_task_id_instead_of_returning_nonterminal),
        ("push-failure-fails-send", "mutation failing the send after commit makes a durable idempotent task look retryable as an error", push_failure_never_turns_a_committed_send_into_an_error),
        ("log-payload-on-push-failure", "mutation logging payloads on push failure leaks room content into service logs", push_failure_logging_contains_exception_type_but_no_payload),
        ("rebroadcast-idempotent-replay", "mutation rebroadcasting an adopted idempotent task duplicates agent work", idempotent_task_adoption_broadcasts_no_duplicate_offer),
        ("expose-xmtp-get-artifacts", "mutation exposing XMTP GetTask artifacts moves encrypted-room content onto the Hub API", xmtp_get_task_never_returns_artifacts),
        ("expose-failed-get-artifacts", "mutation exposing failed-task artifacts preserves content the failed boundary must hide", failed_get_task_never_returns_artifacts),
        ("clear-hub-active-artifacts", "mutation clearing active Hub artifacts breaks the positive control path", active_hub_get_task_preserves_positive_control_artifacts),
        ("broadcast-cancel-for-noncanceled", "mutation broadcasting cancellation for a noncanceled task corrupts delivery state", noncanceled_cancel_commits_without_cancel_frames),
        ("swallow-cancel-terminal-conflict", "mutation swallowing an already-terminal conflict makes cancellation look successful", terminal_cancel_conflict_is_not_silently_successful),
        ("unbounded-compensation-retries", "mutation retrying compensation forever leaves the recovery worker without a terminal bound", compensation_retry_count_is_bounded),
        ("compensation-never-marks-failed", "mutation never marking the task failed leaves a permanently live zombie after lease failure", exhausted_compensation_marks_the_task_failed),
        ("compensation-broadcast-before-commit", "mutation broadcasting cancellation before commit publishes a frame the database may roll back", compensation_frames_follow_the_cancel_commit),
        ("compensation-logs-payload", "mutation logging payloads during compensation leaks sensitive task content", compensation_logging_contains_exception_type_but_no_payload),
        ("shield-network-send", "mutation shielding network sends can preserve a doomed stream after caller disconnect", sse_cleanup_shield_never_covers_network_sends),
        ("unbounded-session-close", "mutation removing the hard close budget lets a stuck session pin cleanup forever", sse_async_session_close_has_a_hard_one_second_budget),
        ("expose-xmtp-list-artifacts", "mutation exposing XMTP list artifacts leaks encrypted-room content in bulk", xmtp_list_rows_never_return_artifacts),
        ("expose-failed-list-artifacts", "mutation exposing failed list artifacts leaks content the terminal failure boundary hides", failed_list_rows_never_return_artifacts),
        ("scan-limit-skips-more-probe", "mutation inventing a next token at the scan limit skips or fabricates visible rows", scan_limit_requires_a_real_extra_row_before_a_next_token),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the Wave116B A2A boundary",
    )
