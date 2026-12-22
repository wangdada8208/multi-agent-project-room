"""Model 53 — Wave 108D helper shutdown bounded-flush and connection-close ordering.

Grounding in Wave 108D (PR #334) on origin/main:

- ``helper/up.ts`` makes SIGINT/SIGTERM shutdown idempotent with a
  ``shuttingDown`` latch.
- Shutdown clears the heartbeat interval, aborts/suspends Hub requests, awaits
  ``supervisor.stopAll()``, races reporter flush with a two-second unreferenced
  timeout, then calls both reporters' ``stop()``.
- Only after reporter stop does it invoke ``server.close(...)`` and
  ``server.closeAllConnections()`` together.  The process resolves after the
  close callback; closeAllConnections prevents idle keep-alive sockets from
  withholding that callback.

Finite scope: wall-clock time is represented by the bounded-timeout race branch,
not by millisecond scheduling.  Socket states are reduced to whether an idle
keep-alive connection can prevent the server close callback.  This preserves the
ordering, idempotence, boundedness, and dual-close safety properties proved here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SHUTDOWN_MODEL = "wave108d-helper-shutdown-bounded-flush-closeallconnections-boundary"

ShutdownMutation = Literal[
    "none",
    "shutdown-not-idempotent",
    "stopall-skipped",
    "flush-unbounded",
    "reporter-stop-omitted",
    "closeall-omitted",
    "closeall-after-callback",
    "resolve-before-callback",
]

# case -> (signal sequence, flush behavior)
SHUTDOWN_CASES = {
    "sigint-fast-flush": ("sigint", "fast-success"),
    "sigterm-slow-flush": ("sigterm", "slow"),
    "double-signal-slow-flush": ("double", "slow"),
    "sigint-flush-failure": ("sigint", "fast-failure"),
}


@dataclass(frozen=True)
class ShutdownState:
    case: str
    stage: str = "running"  # running / second-signal / resources-stopped / seats-stopped / flushing / reporters-stopped / server-close-invoked / close-callback / terminal
    terminal: bool = False
    terminal_outcome: str = ""  # resolved / stuck
    shutdown_passes: int = 0
    second_signal_seen: bool = False
    heartbeat_timer_cleared: bool = False
    hub_requests_stopped: bool = False
    stopall_completed: bool = False
    flush_started: bool = False
    flush_completed: bool = False
    flush_timed_out: bool = False
    workstate_reporter_stopped: bool = False
    heartbeat_reporter_stopped: bool = False
    server_close_called: bool = False
    close_all_connections_called: bool = False
    server_close_callback: bool = False
    resolved: bool = False
    events: tuple[str, ...] = ()


SHUTDOWN_INITIAL = tuple(ShutdownState(case) for case in SHUTDOWN_CASES)


def shutdown_steps(state: ShutdownState, mutation: ShutdownMutation) -> Iterable[tuple[str, ShutdownState]]:
    if state.terminal:
        return
    signals, flush_kind = SHUTDOWN_CASES[state.case]

    if state.stage == "running":
        yield "the first SIGINT or SIGTERM opens the idempotent shutdown latch", replace(
            state,
            stage="second-signal" if signals == "double" else "resources-stopped",
            shutdown_passes=1,
            heartbeat_timer_cleared=True,
            hub_requests_stopped=True,
            events=state.events + ("first-signal", "shutdown-latch-acquired", "clear-heartbeat-interval", "stop-hub-requests"),
        )
        return

    if state.stage == "second-signal":
        idempotent = mutation != "shutdown-not-idempotent"
        yield "a duplicate shutdown signal is ignored while the first shutdown is already in progress", replace(
            state,
            stage="resources-stopped",
            second_signal_seen=True,
            shutdown_passes=state.shutdown_passes if idempotent else state.shutdown_passes + 1,
            heartbeat_timer_cleared=True,
            hub_requests_stopped=True,
            events=state.events + (("second-signal-ignored",) if idempotent else ("mutation-second-signal-restarts-cleanup", "duplicate-clear-heartbeat", "duplicate-stop-hub-requests")),
        )
        return

    if state.stage == "resources-stopped":
        stopall = mutation != "stopall-skipped"
        yield "shutdown awaits supervisor.stopAll before attempting reporter flush", replace(
            state,
            stage="seats-stopped",
            stopall_completed=stopall,
            events=state.events + (("supervisor-stopAll-started", "supervisor-stopAll-completed") if stopall else ("mutation-stopall-skipped",)),
        )
        return

    if state.stage == "seats-stopped":
        yield "reporter flush starts only after seat shutdown and races a two-second unreferenced timeout", replace(
            state,
            stage="flushing",
            flush_started=True,
            events=state.events + ("reporter-flush-started", "arm-flush-timeout-2000ms"),
        )
        return

    if state.stage == "flushing":
        if flush_kind == "slow":
            bounded = mutation != "flush-unbounded"
            if not bounded:
                yield "mutation: a slow unbounded flush leaves shutdown stuck before reporter stop", replace(
                    state,
                    stage="terminal",
                    terminal=True,
                    terminal_outcome="stuck",
                    events=state.events + ("mutation-unbounded-flush-stuck",),
                )
                return
            yield "the two-second timeout wins the race for a slow flush without waiting for network recovery", replace(
                state,
                stage="reporters-stopped",
                flush_timed_out=True,
                workstate_reporter_stopped=mutation != "reporter-stop-omitted",
                heartbeat_reporter_stopped=mutation != "reporter-stop-omitted",
                events=state.events + ("flush-timeout-2000ms-wins",) + (("workstate-reporter-stop", "heartbeat-reporter-stop") if mutation != "reporter-stop-omitted" else ("mutation-reporter-stop-omitted",)),
            )
            return
        yield "a completed or failed fast flush settles before terminal reporter stop", replace(
            state,
            stage="reporters-stopped",
            flush_completed=True,
            workstate_reporter_stopped=mutation != "reporter-stop-omitted",
            heartbeat_reporter_stopped=mutation != "reporter-stop-omitted",
            events=state.events + ("flush-settled-fast",) + (("workstate-reporter-stop", "heartbeat-reporter-stop") if mutation != "reporter-stop-omitted" else ("mutation-reporter-stop-omitted",)),
        )
        return

    if state.stage == "reporters-stopped":
        closeall_now = mutation not in {"closeall-omitted", "closeall-after-callback"}
        events = state.events + ("server.close-called",)
        if closeall_now:
            events += ("server.closeAllConnections-called",)
        elif mutation == "closeall-omitted":
            events += ("mutation-closeAllConnections-omitted",)
        else:
            events += ("mutation-closeAllConnections-delayed",)
        if mutation == "resolve-before-callback":
            yield "mutation: shutdown resolves before the server close callback", replace(
                state,
                stage="terminal",
                terminal=True,
                terminal_outcome="resolved",
                server_close_called=True,
                close_all_connections_called=closeall_now,
                resolved=True,
                events=events + ("mutation-resolve-before-close-callback",),
            )
            return
        yield "server.close and server.closeAllConnections are invoked together before waiting for close completion", replace(
            state,
            stage="server-close-invoked",
            server_close_called=True,
            close_all_connections_called=closeall_now,
            events=events,
        )
        return

    if state.stage == "server-close-invoked":
        if not state.close_all_connections_called and mutation == "closeall-omitted":
            yield "mutation: an idle keep-alive connection prevents the close callback when closeAllConnections is omitted", replace(
                state,
                stage="terminal",
                terminal=True,
                terminal_outcome="stuck",
                events=state.events + ("mutation-idle-keepalive-close-stuck",),
            )
            return
        yield "the server close callback arrives after both close primitives were invoked", replace(
            state,
            stage="close-callback",
            server_close_callback=True,
            events=state.events + ("server-close-callback",),
        )
        return

    if state.stage == "close-callback":
        late_closeall = mutation == "closeall-after-callback"
        yield "shutdown resolves only after the server close callback", replace(
            state,
            stage="terminal",
            terminal=True,
            terminal_outcome="resolved",
            close_all_connections_called=state.close_all_connections_called or late_closeall,
            resolved=True,
            events=state.events + (("mutation-closeAllConnections-after-callback",) if late_closeall else ()) + ("resolve-exit-code",),
        )
        return


def duplicate_helper_shutdown_signals_run_only_one_cleanup_pass(state: ShutdownState) -> bool:
    if not state.terminal or SHUTDOWN_CASES[state.case][0] != "double":
        return True
    return state.shutdown_passes == 1 and "second-signal-ignored" in state.events and "duplicate-clear-heartbeat" not in state.events


def helper_shutdown_clears_hub_timers_and_completes_stopall_before_reporter_flush(state: ShutdownState) -> bool:
    if not state.flush_started:
        return True
    required = ("clear-heartbeat-interval", "stop-hub-requests", "supervisor-stopAll-started", "supervisor-stopAll-completed")
    try:
        flush = state.events.index("reporter-flush-started")
    except ValueError:
        return True
    return all(event in state.events[:flush] for event in required) and state.heartbeat_timer_cleared and state.hub_requests_stopped and state.stopall_completed


def slow_helper_reporter_flush_is_bounded_by_the_two_second_shutdown_race(state: ShutdownState) -> bool:
    if not state.terminal or SHUTDOWN_CASES[state.case][1] != "slow":
        return True
    if state.terminal_outcome == "stuck":
        return False
    try:
        timeout = state.events.index("flush-timeout-2000ms-wins")
        reporter_stop = state.events.index("workstate-reporter-stop")
    except ValueError:
        return False
    return state.flush_timed_out and timeout < reporter_stop


def helper_reporters_are_stopped_before_server_close_begins(state: ShutdownState) -> bool:
    if not state.server_close_called:
        return True
    try:
        workstate_stop = state.events.index("workstate-reporter-stop")
        heartbeat_stop = state.events.index("heartbeat-reporter-stop")
        close = state.events.index("server.close-called")
    except ValueError:
        return False
    return state.workstate_reporter_stopped and state.heartbeat_reporter_stopped and workstate_stop < close and heartbeat_stop < close


def helper_server_close_and_closeallconnections_are_invoked_together_before_waiting(state: ShutdownState) -> bool:
    if not state.server_close_called:
        return True
    try:
        close = state.events.index("server.close-called")
        closeall = state.events.index("server.closeAllConnections-called")
    except ValueError:
        return False
    if closeall != close + 1:
        return False
    if state.server_close_callback:
        callback = state.events.index("server-close-callback")
        return closeall < callback
    return True


def helper_shutdown_resolves_only_after_server_close_callback_with_idle_connections_forcibly_closed(state: ShutdownState) -> bool:
    if not state.terminal:
        return True
    if state.terminal_outcome != "resolved":
        return False
    try:
        closeall = state.events.index("server.closeAllConnections-called")
        callback = state.events.index("server-close-callback")
        resolved = state.events.index("resolve-exit-code")
    except ValueError:
        return False
    return state.close_all_connections_called and state.server_close_callback and closeall < callback < resolved and state.resolved


def fmt_shutdown(state: ShutdownState) -> str:
    return (
        f"helper-shutdown[{state.case}/{state.stage}, flush={state.flush_completed}/{state.flush_timed_out}, "
        f"closeall={state.close_all_connections_called}, callback={state.server_close_callback}, outcome={state.terminal_outcome}]"
    )


def _shutdown_check(invariant: str, predicate, mutation: ShutdownMutation = "none"):
    return bfs_check(
        model=SHUTDOWN_MODEL if mutation == "none" else f"{SHUTDOWN_MODEL}/{mutation}",
        invariant=invariant,
        initial=SHUTDOWN_INITIAL,
        successors=lambda state: shutdown_steps(state, mutation),
        holds=predicate,
    )


SHUTDOWN_SPECS = (
    ("duplicate helper shutdown signals run only one cleanup pass", duplicate_helper_shutdown_signals_run_only_one_cleanup_pass),
    ("helper shutdown clears Hub timers and completes stopAll before reporter flush", helper_shutdown_clears_hub_timers_and_completes_stopall_before_reporter_flush),
    ("slow helper reporter flush is bounded by the two-second shutdown race", slow_helper_reporter_flush_is_bounded_by_the_two_second_shutdown_race),
    ("helper reporters are stopped before server close begins", helper_reporters_are_stopped_before_server_close_begins),
    ("helper server close and closeAllConnections are invoked together before waiting", helper_server_close_and_closeallconnections_are_invoked_together_before_waiting),
    ("helper shutdown resolves only after close callback with idle connections forcibly closed", helper_shutdown_resolves_only_after_server_close_callback_with_idle_connections_forcibly_closed),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_shutdown_check(name, predicate), fmt_shutdown, "proved") for name, predicate in SHUTDOWN_SPECS]

    variants = (
        ("shutdown-not-idempotent", "mutation without the shutdown latch repeats cleanup for duplicate signals", duplicate_helper_shutdown_signals_run_only_one_cleanup_pass),
        ("stopall-skipped", "mutation skipping stopAll starts reporter flush while seats remain live", helper_shutdown_clears_hub_timers_and_completes_stopall_before_reporter_flush),
        ("flush-unbounded", "mutation removing the two-second flush race strands shutdown on a slow network", slow_helper_reporter_flush_is_bounded_by_the_two_second_shutdown_race),
        ("reporter-stop-omitted", "mutation omitting reporter stop lets late lane work survive server shutdown", helper_reporters_are_stopped_before_server_close_begins),
        ("closeall-omitted", "mutation omitting closeAllConnections lets idle keep-alive sockets block close", helper_server_close_and_closeallconnections_are_invoked_together_before_waiting),
        ("closeall-after-callback", "mutation delaying closeAllConnections breaks the dual-close invocation ordering", helper_server_close_and_closeallconnections_are_invoked_together_before_waiting),
        ("resolve-before-callback", "mutation resolving before the close callback breaks terminal shutdown ordering", helper_shutdown_resolves_only_after_server_close_callback_with_idle_connections_forcibly_closed),
    )
    return [(_shutdown_check(invariant, predicate, mutation), fmt_shutdown, "counterexample") for mutation, invariant, predicate in variants]
