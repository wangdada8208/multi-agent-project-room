"""Model 56 — Wave 111D bot-bridge inbound, exec, and XMTP lifecycle bounds.

Grounding in Wave 111D (PR #344) on origin/main:

- ``workers/xmtp-member/src/bot-bridge.ts`` serializes inbound text handling
  through one active pump and a bounded pending queue (production default 64).
  Overflow resolves the callback immediately as a counted drop; accepted work
  is started in FIFO order and the callback resolves only after processing.
- ``execReply`` spawns the operator-configured command without forwarding the
  wake key, uses a POSIX process group where available, and escalates SIGTERM
  to SIGKILL.  Output is captured by bytes and truncated as a UTF-8 prefix.
- ``boundedXmtpCall`` combines a positive timeout with an abort signal, clears
  the timer/listener on settlement, and settles exactly once.  The send path
  wraps both group synchronization and message send, and sends only after a
  usable group check.

Finite scope: the pending queue capacity and output byte cap are scaled down to
small finite constants so every overflow/truncation interleaving is reachable.
The production values are pinned by source anchors.  Process signal delivery is
modeled at ordering boundaries, not as operating-system scheduling.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

INBOUND_MODEL = "wave111d-bridge-inbound-fifo-bounded-drop-accounting"
EXEC_MODEL = "wave111d-bridge-exec-utf8-byte-prefix-and-output-boundary"
PROCESS_MODEL = "wave111d-bridge-exec-process-tree-shutdown-and-secret-env-boundary"
XMTP_MODEL = "wave111d-bridge-xmtp-call-timeout-abort-single-settlement"
SEND_SEQ_MODEL = "wave111d-bridge-send-usable-group-before-bounded-send"

# ── Machine 1: FIFO serial inbound pump with counted bounded drops ────────

INBOUND_EVENTS = ("m1", "m2", "m3", "m4", "m5")
INBOUND_CAPACITY = 2  # finite witness for the production bounded capacity 64

InboundMutation = Literal[
    "none",
    "unbounded-queue",
    "lifo-pump",
    "resolve-before-process",
    "drop-without-count",
    "drop-report-suppressed",
    "lose-accepted-event",
]


@dataclass(frozen=True)
class InboundState:
    arrivals: tuple[str, ...] = INBOUND_EVENTS
    accepted_order: tuple[str, ...] = ()
    queue: tuple[str, ...] = ()
    active: str | None = None
    start_order: tuple[str, ...] = ()
    processed: tuple[str, ...] = ()
    resolutions: tuple[str, ...] = ()
    dropped: tuple[str, ...] = ()
    unreported_drops: int = 0
    reported_drops: int = 0
    events: tuple[str, ...] = ()


INBOUND_INITIAL = (InboundState(),)


def _pop_for_pump(queue: tuple[str, ...], mutation: InboundMutation) -> tuple[str, tuple[str, ...]]:
    if mutation == "lifo-pump":
        return queue[-1], queue[:-1]
    return queue[0], queue[1:]


def inbound_steps(state: InboundState, mutation: InboundMutation) -> Iterable[tuple[str, InboundState]]:
    # A newly arriving callback can interleave with completion of the active
    # handler.  Both directions are enumerated; BFS therefore checks every
    # finite interleaving rather than sampling one scheduling outcome.
    if state.arrivals:
        event = state.arrivals[0]
        rest = state.arrivals[1:]
        capacity_full = len(state.queue) >= INBOUND_CAPACITY and mutation != "unbounded-queue"
        if capacity_full:
            counted = mutation != "drop-without-count"
            yield "drop an overflowing inbound callback immediately and count it for the next empty-pump report", replace(
                state,
                arrivals=rest,
                dropped=state.dropped + (event,),
                unreported_drops=state.unreported_drops + (1 if counted else 0),
                resolutions=state.resolutions + (event,),
                events=state.events + (("counted-overflow-drop",) if counted else ("mutation-drop-without-count",)),
            )
        else:
            accepted_order = state.accepted_order + (event,)
            queue = state.queue if mutation == "lose-accepted-event" else state.queue + (event,)
            active = state.active
            start_order = state.start_order
            events = state.events + (("mutation-lose-accepted-event",) if mutation == "lose-accepted-event" else ("accepted-inbound-event",))
            resolutions = state.resolutions + ((event,) if mutation == "resolve-before-process" else ())
            if mutation == "resolve-before-process":
                events += ("mutation-resolve-before-process",)
            if active is None and queue:
                active, queue = _pop_for_pump(queue, mutation)
                start_order += (active,)
                events += ("pump-start-inbound",)
            yield "accept an inbound callback into the bounded FIFO backlog and start the pump when idle", replace(
                state,
                arrivals=rest,
                accepted_order=accepted_order,
                queue=queue,
                active=active,
                start_order=start_order,
                resolutions=resolutions,
                events=events,
            )

    if state.active is not None:
        finished = state.active
        processed = state.processed + (finished,)
        resolutions = state.resolutions + ((finished,) if finished not in state.resolutions else ())
        queue = state.queue
        active = None
        start_order = state.start_order
        events = state.events + ("inbound-process-complete", "resolve-inbound-callback")
        unreported = state.unreported_drops
        reported = state.reported_drops
        if queue:
            active, queue = _pop_for_pump(queue, mutation)
            start_order += (active,)
            events += ("pump-start-inbound",)
        elif unreported:
            if mutation == "drop-report-suppressed":
                events += ("mutation-drop-report-suppressed",)
            else:
                reported += unreported
                unreported = 0
                events += ("report-counted-overflow-drops", "reset-drop-counter")
        yield "finish the single active inbound handler then immediately pump the next FIFO item or report drops", replace(
            state,
            queue=queue,
            active=active,
            start_order=start_order,
            processed=processed,
            resolutions=resolutions,
            unreported_drops=unreported,
            reported_drops=reported,
            events=events,
        )


def inbound_backlog_never_exceeds_the_bounded_capacity(state: InboundState) -> bool:
    return len(state.queue) <= INBOUND_CAPACITY


def inbound_accepts_start_in_fifo_order(state: InboundState) -> bool:
    positions = {event: index for index, event in enumerate(state.accepted_order)}
    for left, right in zip(state.start_order, state.start_order[1:]):
        if positions.get(left, 10_000) >= positions.get(right, 10_000):
            return False
    return True


def inbound_pump_has_at_most_one_active_execution_and_no_idle_backlog(state: InboundState) -> bool:
    if state.active is None:
        return not state.queue
    return True


def inbound_callbacks_resolve_only_after_processing_or_counted_drop(state: InboundState) -> bool:
    for event in state.resolutions:
        if event not in state.processed and event not in state.dropped:
            return False
    return True


def inbound_overflow_drops_are_counted_reported_and_reset_on_drain(state: InboundState) -> bool:
    if state.reported_drops + state.unreported_drops != len(state.dropped):
        return False
    if state.active is None and not state.queue:
        return state.unreported_drops == 0
    return True


def inbound_dropped_events_never_enter_processing_and_resolve_immediately(state: InboundState) -> bool:
    for event in state.dropped:
        if event in state.processed or event in state.queue or event == state.active:
            return False
        if event not in state.resolutions:
            return False
    return True


def inbound_accepted_events_are_neither_lost_nor_duplicated(state: InboundState) -> bool:
    for event in state.accepted_order:
        copies = state.queue.count(event) + state.processed.count(event) + (1 if state.active == event else 0)
        if copies != 1:
            return False
    return True


def fmt_inbound(state: InboundState) -> str:
    return f"inbound[q={state.queue}, active={state.active}, processed={state.processed}, dropped={len(state.dropped)}]"


# ── Machine 2: UTF-8 byte-prefix reply truncation ─────────────────────────

EXEC_CAP_BYTES = 8  # scaled finite witness for production MAX_REPLY_BYTES = 64 KiB

# case -> (output, exit code)
EXEC_CASES = {
    "ascii-short-success": ("abc", 0),
    "exact-cap-success": ("abcdefgh", 0),
    "over-cap-ascii-success": ("abcdefghij", 0),
    "multibyte-boundary-success": ("abcd🙂xy", 0),
    "mixed-multibyte-success": ("ab中文字🙂zz", 0),
    "empty-success": ("   \n", 0),
    "nonzero-exit": ("useful but failed", 2),
}

ExecMutation = Literal[
    "none",
    "utf16-slice",
    "unbounded-output",
    "whitespace-replied",
    "capture-unbounded",
]


def _utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def _byte_prefix(text: str, cap: int) -> str:
    used = 0
    end = 0
    for char in text:
        width = len(char.encode("utf-8"))
        if used + width > cap:
            break
        used += width
        end += len(char)
    return text[:end]


@dataclass(frozen=True)
class ExecOutputState:
    case: str
    terminal: bool = False
    reply: str | None = None
    reply_bytes: int = 0
    captured_bytes: int = 0
    split_multibyte: bool = False
    whitespace_empty_accepted: bool = False
    events: tuple[str, ...] = ()


EXEC_INITIAL = tuple(ExecOutputState(case) for case in EXEC_CASES)


def exec_output_steps(state: ExecOutputState, mutation: ExecMutation) -> Iterable[tuple[str, ExecOutputState]]:
    if state.terminal:
        return
    output, code = EXEC_CASES[state.case]
    output_bytes = _utf8_len(output)
    if mutation == "capture-unbounded":
        captured = output_bytes
    else:
        captured = min(output_bytes, EXEC_CAP_BYTES + 1)

    if mutation == "unbounded-output":
        raw_reply = output
    elif mutation == "utf16-slice":
        # A UTF-16/code-unit style slice can cut the emoji in the multibyte case.
        raw_reply = output[:EXEC_CAP_BYTES]
    else:
        raw_reply = _byte_prefix(output, EXEC_CAP_BYTES)

    trimmed = raw_reply.strip()
    split = _utf8_len(trimmed) != len(trimmed.encode("utf-8")) or (mutation == "utf16-slice" and "🙂" in output and _utf8_len(raw_reply) > EXEC_CAP_BYTES)
    empty_bad = mutation == "whitespace-replied" and not trimmed
    reply = None
    if code == 0 and (trimmed or empty_bad):
        reply = trimmed if not empty_bad else raw_reply
    yield "close the child output path then decode trim and byte-cap the reply", replace(
        state,
        terminal=True,
        reply=reply,
        reply_bytes=_utf8_len(reply) if reply is not None else 0,
        captured_bytes=captured,
        split_multibyte=split,
        whitespace_empty_accepted=empty_bad,
        events=("capture-child-stdout-bytes", "decode-utf8", "utf8-byte-prefix", "trim-empty-to-null", "close-settles-once"),
    )


def exec_reply_never_exceeds_the_byte_cap(state: ExecOutputState) -> bool:
    if not state.terminal or state.reply is None:
        return True
    return state.reply_bytes <= EXEC_CAP_BYTES


def exec_reply_truncation_never_splits_a_multibyte_character(state: ExecOutputState) -> bool:
    if not state.terminal:
        return True
    return not state.split_multibyte


def exec_stdout_capture_is_bounded_independent_of_chunking(state: ExecOutputState) -> bool:
    if not state.terminal:
        return True
    return state.captured_bytes <= EXEC_CAP_BYTES + 1


def exec_reply_is_sent_only_for_nonempty_successful_output(state: ExecOutputState) -> bool:
    if not state.terminal:
        return True
    output, code = EXEC_CASES[state.case]
    if code != 0 or not output.strip():
        return state.reply is None and not state.whitespace_empty_accepted
    return state.reply is not None


def fmt_exec_output(state: ExecOutputState) -> str:
    return f"execout[{state.case}, bytes={state.reply_bytes}, reply={'yes' if state.reply is not None else 'no'}]"


# ── Machine 3: child process-tree shutdown and wake-key environment ───────

# case -> (platform, trigger, wake key configured)
PROCESS_CASES = {
    "posix-timeout-wake-key": ("posix", "timeout", True),
    "posix-abort-wake-key": ("posix", "abort", True),
    "windows-timeout-wake-key": ("win32", "timeout", True),
    "posix-timeout-no-key": ("posix", "timeout", False),
}

ProcessMutation = Literal[
    "none",
    "child-only-signal",
    "sigkill-before-term",
    "duplicate-termination",
    "wake-key-leaked",
]


@dataclass(frozen=True)
class ProcessState:
    case: str
    terminal: bool = False
    spawned_detached: bool = False
    wake_key_removed: bool = False
    termination_started: bool = False
    sigterm_group: bool = False
    sigterm_child_only: bool = False
    sigkill_escalated: bool = False
    settled_once: bool = False
    events: tuple[str, ...] = ()


PROCESS_INITIAL = tuple(ProcessState(case) for case in PROCESS_CASES)


def process_steps(state: ProcessState, mutation: ProcessMutation) -> Iterable[tuple[str, ProcessState]]:
    if state.terminal:
        return
    platform, trigger, wake_key = PROCESS_CASES[state.case]
    posix = platform == "posix"
    events = ["spawn-sh-c-stdio-pipe"]
    if posix:
        events.append("spawn-detached-process-group")
    if mutation == "wake-key-leaked":
        events.append("mutation-wake-key-leaked")
    else:
        events.append("wake-key-env-filtered")
    events.append("abort-or-timeout-trigger")

    sigterm_group = False
    sigterm_child = False
    sigkill = False
    if mutation == "sigkill-before-term":
        events.extend(["mutation-sigkill-before-sigterm", "sigterm-too-late"])
        sigkill = True
        sigterm_group = posix
    elif mutation == "child-only-signal":
        events.extend(["mutation-child-only-sigterm", "sigkill-child-only-after-100ms"])
        sigterm_child = True
        sigkill = True
    else:
        if posix:
            events.append("sigterm-negative-pid-process-group")
            sigterm_group = True
        else:
            events.append("windows-child-sigterm")
            sigterm_child = True
        events.append("sigkill-after-100ms-unref-timer")
        sigkill = True
    if mutation == "duplicate-termination":
        events.append("mutation-duplicate-termination-pass")
    events.append("finish-settles-once")

    yield "terminate the child tree once with SIGTERM then bounded SIGKILL escalation", replace(
        state,
        terminal=True,
        spawned_detached=posix,
        wake_key_removed=mutation != "wake-key-leaked",
        termination_started=True,
        sigterm_group=sigterm_group,
        sigterm_child_only=sigterm_child,
        sigkill_escalated=sigkill,
        settled_once=True,
        events=tuple(events),
    )


def posix_exec_shutdown_targets_the_process_group_before_sigkill(state: ProcessState) -> bool:
    if not state.terminal or PROCESS_CASES[state.case][0] != "posix":
        return True
    return (
        state.spawned_detached
        and state.sigterm_group
        and state.sigkill_escalated
        and "sigterm-negative-pid-process-group" in state.events
        and state.events.index("sigterm-negative-pid-process-group") < state.events.index("sigkill-after-100ms-unref-timer")
    )


def exec_termination_is_single_bounded_and_idempotent(state: ProcessState) -> bool:
    if not state.terminal:
        return True
    return (
        state.termination_started
        and state.sigkill_escalated
        and state.settled_once
        and "mutation-duplicate-termination-pass" not in state.events
        and "mutation-sigkill-before-sigterm" not in state.events
    )


def exec_child_environment_never_contains_the_wake_key(state: ProcessState) -> bool:
    if not state.terminal or not PROCESS_CASES[state.case][2]:
        return True
    return state.wake_key_removed and "wake-key-env-filtered" in state.events


def exec_close_error_and_finish_paths_settle_exactly_once(state: ProcessState) -> bool:
    if not state.terminal:
        return True
    return state.settled_once and "finish-settles-once" in state.events


def fmt_process(state: ProcessState) -> str:
    return f"process[{state.case}, groupterm={state.sigterm_group}, kill={state.sigkill_escalated}, keyremoved={state.wake_key_removed}]"


# ── Machine 4: bounded XMTP calls settle once under timeout or abort ──────

# case -> (call kind, completion behavior)
XMTP_CASES = {
    "sync-fast": ("sync", "fast"),
    "sync-hang": ("sync", "hang"),
    "send-fast": ("send", "fast"),
    "send-hang": ("send", "hang"),
    "send-abort-before": ("send", "abort-before"),
    "sync-abort-during": ("sync", "abort-during"),
}

XmtpMutation = Literal[
    "none",
    "timeout-omitted",
    "abort-ignored",
    "double-settlement",
    "listener-left",
]


@dataclass(frozen=True)
class XmtpCallState:
    case: str
    terminal: bool = False
    outcome: str = ""
    timeout_armed: bool = False
    timeout_fired: bool = False
    abort_listener_removed: bool = False
    timer_cleared: bool = False
    settle_count: int = 0
    events: tuple[str, ...] = ()


XMTP_INITIAL = tuple(XmtpCallState(case) for case in XMTP_CASES)


def xmtp_call_steps(state: XmtpCallState, mutation: XmtpMutation) -> Iterable[tuple[str, XmtpCallState]]:
    if state.terminal:
        return
    kind, behavior = XMTP_CASES[state.case]
    events = [f"start-{kind}-xmtp-work"]
    timeout_armed = mutation != "timeout-omitted"
    events.append("arm-positive-timeout" if timeout_armed else "mutation-timeout-omitted")

    outcome = "success"
    timeout_fired = False
    if behavior == "hang":
        if timeout_armed:
            outcome = "timeout"
            timeout_fired = True
            events.append("timeout-rejects-xmtp-call")
        else:
            outcome = "pending"
            events.append("mutation-hung-call-pending")
    elif behavior == "abort-before" or behavior == "abort-during":
        if mutation == "abort-ignored":
            outcome = "success" if behavior == "abort-during" else "pending"
            events.append("mutation-abort-ignored")
        else:
            outcome = "aborted"
            events.append("abort-rejects-xmtp-call")
    else:
        events.append("work-resolves-before-timeout")

    settle_count = 1
    if mutation == "double-settlement" and behavior == "fast":
        settle_count = 2
        events.append("mutation-double-settlement")
    listener_removed = mutation != "listener-left"
    timer_cleared = timeout_armed
    events.append("clear-timeout-and-remove-abort-listener" if listener_removed else "mutation-abort-listener-left")

    yield "settle the bounded XMTP promise exactly once through success timeout or abort", replace(
        state,
        terminal=True,
        outcome=outcome,
        timeout_armed=timeout_armed,
        timeout_fired=timeout_fired,
        abort_listener_removed=listener_removed,
        timer_cleared=timer_cleared,
        settle_count=settle_count,
        events=tuple(events),
    )


def xmtp_calls_are_bounded_by_a_positive_timeout(state: XmtpCallState) -> bool:
    if not state.terminal:
        return True
    return state.timeout_armed and state.outcome != "pending"


def xmtp_abort_rejects_promptly_and_cleans_the_listener(state: XmtpCallState) -> bool:
    if not state.terminal or XMTP_CASES[state.case][1] not in {"abort-before", "abort-during"}:
        return True
    return state.outcome == "aborted" and state.abort_listener_removed


def xmtp_promises_settle_exactly_once_and_clear_timers(state: XmtpCallState) -> bool:
    if not state.terminal:
        return True
    return state.settle_count == 1 and state.timer_cleared


def xmtp_timeout_rejects_hung_sync_and_send_work(state: XmtpCallState) -> bool:
    if not state.terminal or XMTP_CASES[state.case][1] != "hang":
        return True
    return state.outcome == "timeout" and state.timeout_fired


def fmt_xmtp_call(state: XmtpCallState) -> str:
    return f"xmtp[{state.case}, outcome={state.outcome or '-'}, settles={state.settle_count}]"


# ── Machine 5: group synchronization precedes bounded send ────────────────

# case -> group usable
SEND_CASES = {
    "group-usable": True,
    "group-unusable": False,
}

SendMutation = Literal[
    "none",
    "send-before-sync",
    "send-unbounded",
    "send-despite-unusable",
]


@dataclass(frozen=True)
class SendSeqState:
    case: str
    stage: str = "send-entry"
    terminal: bool = False
    sync_called: bool = False
    sync_bounded: bool = False
    sync_result: bool = False
    send_called: bool = False
    send_bounded: bool = False
    stopped_unusable: bool = False
    events: tuple[str, ...] = ()


SEND_INITIAL = tuple(SendSeqState(case) for case in SEND_CASES)


def send_sequence_steps(state: SendSeqState, mutation: SendMutation) -> Iterable[tuple[str, SendSeqState]]:
    if state.terminal:
        return
    usable = SEND_CASES[state.case]
    if mutation == "send-before-sync":
        yield "mutation: send text before synchronizing group usability", replace(
            state,
            terminal=True,
            send_called=True,
            send_bounded=True,
            events=("mutation-send-before-sync",),
        )
        return

    events = ["bounded-syncGroup-call"]
    if mutation == "send-despite-unusable" and not usable:
        yield "mutation: send even though the synchronized group is unusable", replace(
            state,
            terminal=True,
            sync_called=True,
            sync_bounded=True,
            sync_result=False,
            send_called=True,
            send_bounded=True,
            events=tuple(events + ["group-unusable", "mutation-send-despite-unusable", "bounded-sendText-call"]),
        )
        return

    if not usable:
        yield "stop the bridge without sending when the synchronized group is unusable", replace(
            state,
            terminal=True,
            sync_called=True,
            sync_bounded=True,
            sync_result=False,
            stopped_unusable=True,
            events=tuple(events + ["group-unusable", "stop-bridge-no-send"]),
        )
        return

    bounded_send = mutation != "send-unbounded"
    yield "send only after usable group synchronization and bound the send call itself", replace(
        state,
        terminal=True,
        sync_called=True,
        sync_bounded=True,
        sync_result=True,
        send_called=True,
        send_bounded=bounded_send,
        events=tuple(events + ["group-usable", "bounded-sendText-call" if bounded_send else "mutation-unbounded-sendText"]),
    )


def send_text_never_runs_before_successful_group_synchronization(state: SendSeqState) -> bool:
    if not state.terminal or not state.send_called:
        return True
    return state.sync_called and state.sync_result and "bounded-syncGroup-call" in state.events


def unusable_group_stops_the_bridge_without_send_text(state: SendSeqState) -> bool:
    if not state.terminal or state.case != "group-unusable":
        return True
    return state.stopped_unusable and not state.send_called


def sync_and_send_are_each_inside_bounded_xmtp_calls(state: SendSeqState) -> bool:
    if not state.terminal:
        return True
    if state.sync_called and not state.sync_bounded:
        return False
    if state.send_called and not state.send_bounded:
        return False
    return True


def fmt_send_sequence(state: SendSeqState) -> str:
    return f"sendseq[{state.case}, sync={state.sync_called}/{state.sync_result}, send={state.send_called}]"


# ── Check wiring ───────────────────────────────────────────────────────────

def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


INBOUND_SPECS = (
    ("inbound backlog never exceeds the bounded capacity", inbound_backlog_never_exceeds_the_bounded_capacity),
    ("inbound accepted events start in FIFO order", inbound_accepts_start_in_fifo_order),
    ("inbound pump has at most one active execution and no idle backlog", inbound_pump_has_at_most_one_active_execution_and_no_idle_backlog),
    ("inbound callbacks resolve only after processing or counted drop", inbound_callbacks_resolve_only_after_processing_or_counted_drop),
    ("inbound overflow drops are counted reported and reset on drain", inbound_overflow_drops_are_counted_reported_and_reset_on_drain),
    ("inbound dropped events never enter processing and resolve immediately", inbound_dropped_events_never_enter_processing_and_resolve_immediately),
    ("inbound accepted events are neither lost nor duplicated", inbound_accepted_events_are_neither_lost_nor_duplicated),
)

EXEC_SPECS = (
    ("exec reply never exceeds the byte cap", exec_reply_never_exceeds_the_byte_cap),
    ("exec reply truncation never splits a multibyte character", exec_reply_truncation_never_splits_a_multibyte_character),
    ("exec stdout capture is bounded independent of chunking", exec_stdout_capture_is_bounded_independent_of_chunking),
    ("exec reply is sent only for nonempty successful output", exec_reply_is_sent_only_for_nonempty_successful_output),
)

PROCESS_SPECS = (
    ("POSIX exec shutdown targets the process group before SIGKILL", posix_exec_shutdown_targets_the_process_group_before_sigkill),
    ("exec termination is single bounded and idempotent", exec_termination_is_single_bounded_and_idempotent),
    ("exec child environment never contains the wake key", exec_child_environment_never_contains_the_wake_key),
    ("exec close error and finish paths settle exactly once", exec_close_error_and_finish_paths_settle_exactly_once),
)

XMTP_SPECS = (
    ("XMTP calls are bounded by a positive timeout", xmtp_calls_are_bounded_by_a_positive_timeout),
    ("XMTP abort rejects promptly and cleans the listener", xmtp_abort_rejects_promptly_and_cleans_the_listener),
    ("XMTP promises settle exactly once and clear timers", xmtp_promises_settle_exactly_once_and_clear_timers),
    ("XMTP timeout rejects hung sync and send work", xmtp_timeout_rejects_hung_sync_and_send_work),
)

SEND_SPECS = (
    ("sendText never runs before successful group synchronization", send_text_never_runs_before_successful_group_synchronization),
    ("unusable group stops the bridge without sendText", unusable_group_stops_the_bridge_without_send_text),
    ("sync and send are each inside bounded XMTP calls", sync_and_send_are_each_inside_bounded_xmtp_calls),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(INBOUND_MODEL, name, INBOUND_INITIAL, inbound_steps, predicate), fmt_inbound, "proved")
            for name, predicate in INBOUND_SPECS
        ]
        checks.extend(
            (_check(EXEC_MODEL, name, EXEC_INITIAL, exec_output_steps, predicate), fmt_exec_output, "proved")
            for name, predicate in EXEC_SPECS
        )
        checks.extend(
            (_check(PROCESS_MODEL, name, PROCESS_INITIAL, process_steps, predicate), fmt_process, "proved")
            for name, predicate in PROCESS_SPECS
        )
        checks.extend(
            (_check(XMTP_MODEL, name, XMTP_INITIAL, xmtp_call_steps, predicate), fmt_xmtp_call, "proved")
            for name, predicate in XMTP_SPECS
        )
        checks.extend(
            (_check(SEND_SEQ_MODEL, name, SEND_INITIAL, send_sequence_steps, predicate), fmt_send_sequence, "proved")
            for name, predicate in SEND_SPECS
        )
        return checks

    checks = []
    inbound_variants = (
        ("unbounded-queue", "mutation admitting unbounded backlog breaks the resource ceiling", inbound_backlog_never_exceeds_the_bounded_capacity),
        ("lifo-pump", "mutation pumping LIFO reorders stale inbound work", inbound_accepts_start_in_fifo_order),
        ("resolve-before-process", "mutation resolving callbacks before processing loses backpressure truth", inbound_callbacks_resolve_only_after_processing_or_counted_drop),
        ("drop-without-count", "mutation dropping overflow without counting hides loss", inbound_overflow_drops_are_counted_reported_and_reset_on_drain),
        ("drop-report-suppressed", "mutation suppressing the drain report leaves counted loss invisible", inbound_overflow_drops_are_counted_reported_and_reset_on_drain),
        ("lose-accepted-event", "mutation losing accepted events breaks exactly once queue ownership", inbound_accepted_events_are_neither_lost_nor_duplicated),
    )
    checks.extend(
        (_check(INBOUND_MODEL, invariant, INBOUND_INITIAL, inbound_steps, predicate, mutation), fmt_inbound, "counterexample")
        for mutation, invariant, predicate in inbound_variants
    )
    exec_variants = (
        ("utf16-slice", "mutation slicing by UTF-16 units can split multibyte output", exec_reply_truncation_never_splits_a_multibyte_character),
        ("unbounded-output", "mutation returning unbounded child output breaks the byte cap", exec_reply_never_exceeds_the_byte_cap),
        ("whitespace-replied", "mutation accepting whitespace output sends an empty reply", exec_reply_is_sent_only_for_nonempty_successful_output),
        ("capture-unbounded", "mutation capturing unbounded stdout defeats chunk independent bounding", exec_stdout_capture_is_bounded_independent_of_chunking),
    )
    checks.extend(
        (_check(EXEC_MODEL, invariant, EXEC_INITIAL, exec_output_steps, predicate, mutation), fmt_exec_output, "counterexample")
        for mutation, invariant, predicate in exec_variants
    )
    process_variants = (
        ("child-only-signal", "mutation signaling only the shell leaves the process tree behind", posix_exec_shutdown_targets_the_process_group_before_sigkill),
        ("sigkill-before-term", "mutation escalating to SIGKILL first removes graceful shutdown order", exec_termination_is_single_bounded_and_idempotent),
        ("duplicate-termination", "mutation running duplicate termination passes breaks idempotence", exec_termination_is_single_bounded_and_idempotent),
        ("wake-key-leaked", "mutation forwarding the wake key exposes the automation secret to the child", exec_child_environment_never_contains_the_wake_key),
    )
    checks.extend(
        (_check(PROCESS_MODEL, invariant, PROCESS_INITIAL, process_steps, predicate, mutation), fmt_process, "counterexample")
        for mutation, invariant, predicate in process_variants
    )
    xmtp_variants = (
        ("timeout-omitted", "mutation omitting the timeout lets hung XMTP calls pin the bridge", xmtp_calls_are_bounded_by_a_positive_timeout),
        ("abort-ignored", "mutation ignoring abort prevents interruption aware shutdown", xmtp_abort_rejects_promptly_and_cleans_the_listener),
        ("double-settlement", "mutation settling twice corrupts send outcome accounting", xmtp_promises_settle_exactly_once_and_clear_timers),
        ("listener-left", "mutation leaving the abort listener retains stale closure state", xmtp_abort_rejects_promptly_and_cleans_the_listener),
    )
    checks.extend(
        (_check(XMTP_MODEL, invariant, XMTP_INITIAL, xmtp_call_steps, predicate, mutation), fmt_xmtp_call, "counterexample")
        for mutation, invariant, predicate in xmtp_variants
    )
    send_variants = (
        ("send-before-sync", "mutation sending before group sync reverses the safety order", send_text_never_runs_before_successful_group_synchronization),
        ("send-unbounded", "mutation unbounding sendText lets a hung send pin the bridge", sync_and_send_are_each_inside_bounded_xmtp_calls),
        ("send-despite-unusable", "mutation sending after an unusable group result violates fail closed behavior", unusable_group_stops_the_bridge_without_send_text),
    )
    checks.extend(
        (_check(SEND_SEQ_MODEL, invariant, SEND_INITIAL, send_sequence_steps, predicate, mutation), fmt_send_sequence, "counterexample")
        for mutation, invariant, predicate in send_variants
    )
    return checks
