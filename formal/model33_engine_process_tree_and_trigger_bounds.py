"""Model 33 — CLI process trees/output caps, trigger cursor retention, and bounded engine/connector reads.

Grounding (real code after the Wave 90A boundary fixes in this branch):

- ``runCli`` spawns every CLI engine with ``shell: false`` and, outside Windows,
  ``detached: true``.  Its termination path sends SIGTERM to the direct child and
  the process group, schedules a SIGKILL upgrade, and—after the Wave 90A fix—
  sends one final group SIGKILL when the direct child closes so a grandchild
  that ignored SIGTERM cannot survive as an orphan.  Output chunks are copied
  before retention, so retaining a slice cannot keep a large backing ArrayBuffer
  alive.  Codex output files are read through a loop that stops as soon as more
  than ``MAX_REPLY_BYTES`` have been observed.  See
  ``workers/xmtp-member/src/engines/cliEngines.ts`` and ``engines/index.ts``.
- ``TriggerEngine`` hashes ``triggerId`` and ``eventId`` with an embedded NUL
  separator through SHA-256 before truncation, retains only the last
  ``MAX_SEEN_IDS`` deduplication keys, and withholds the Gmail history cursor
  when rate limiting or a full approval queue interrupts processing.  Gmail
  trigger responses use ``readJsonResponseBounded``.  See
  ``workers/xmtp-member/src/triggers.ts``.
- OpenAI-compatible, webhook, legacy http-model, and Gmail receipt connector
  JSON bodies pass through ``readJsonResponseBounded``.  HTTP engine text is
  truncated at ``MAX_REPLY_BYTES`` on a valid UTF-8 sequence boundary after the
  Wave 90A fix, so replacement-character expansion cannot re-cross the cap.
  Gmail attachment metadata/data have separate encoded and decoded byte caps.
  See ``workers/xmtp-member/src/engines/httpEngines.ts``, ``modelComplete.ts``,
  ``engines/types.ts``, ``hubHttp.ts``, and ``connectors/gmailReceipt.ts``.

Finite scope and honesty boundary: the three machines are independent, avoiding
an artificial product of unrelated state.  The process machine models one direct
child and one grandchild in that child's POSIX process group; this is the minimum
shape that distinguishes direct-child termination from process-tree termination.
It models SIGKILL as fatal once delivered, which is the operating-system meaning
of SIGKILL, but it does not model PID reuse or kernel scheduler timing.  Byte caps
are represented exactly where they matter; chunk sizes are representatives chosen
to cross those caps in one or two transitions.

The trigger cursor machine models the first interrupted event.  Later events are
behind the same ``break`` and are strictly less exposed than that first event.
The request-id machine uses real SHA-256 for a finite adversarial corpus that
includes concatenation-ambiguous and over-long-prefix inputs.  It proves the
encoding and finite-corpus separation actually implemented; universal collision
resistance of SHA-256/truncated SHA-256 is a cryptographic assumption outside any
finite-state checker and is not claimed.  The bounded-reader machines collapse a
network chunk to its retained byte count after the reader boundary; like Model 32,
they do not claim a network implementation cannot transiently materialize one
chunk before user code can reject it.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CliMutation = Literal[
    "none",
    "shell-true",
    "detached-disabled",
    "kill-group-skipped",
    "overflow-marks-truncated-without-kill",
    "output-copy-shares-large-chunk",
    "output-file-read-unbounded",
]
TriggerMutation = Literal[
    "none",
    "full-advances-cursor",
    "rate-limit-marks-seen",
    "seen-slice-removed",
    "requestid-nul-separator-removed",
    "requestid-prefix-truncated",
    "gmail-json-boundary-removed",
]
HttpMutation = Literal[
    "none",
    "json-boundary-removed",
    "too-large-error-swallowed",
    "truncate-skipped",
    "truncate-splits-utf8",
    "gmail-json-boundary-removed",
    "gmail-attachment-cap-skipped",
]

CLI_MODEL = "cli-engine-process-tree-and-output-cap"
TRIGGER_MODEL = "trigger-cursor-retention-and-request-id-collision"
HTTP_MODEL = "http-model-and-connector-bounded-response"


# ── CLI process tree, output backing store, and Codex file boundary ─────────

CLI_CAP = 8
CLI_FILE_CAP = 8
CLI_ENGINES = ("claude-code", "codex", "gemini-cli", "cli-agent")


@dataclass(frozen=True)
class CliState:
    mode: str  # start / spawn / lifecycle / output-file

    engine: str = ""
    spawn_done: bool = False
    shell_used: bool = False
    detached: bool = False
    platform: str = "linux"

    scenario: str = ""
    out_chunks: tuple[int, ...] = ()
    err_chunks: tuple[int, ...] = ()
    out_index: int = 0
    err_index: int = 0
    out_observed: int = 0
    err_observed: int = 0
    out_retained: int = 0
    err_retained: int = 0
    out_backing: int = 0
    err_backing: int = 0
    out_overflow: bool = False
    err_overflow: bool = False
    truncated: bool = False
    termination_reason: str = ""  # "" / external-abort / timeout / stdout-cap / stderr-cap
    term_main_sent: bool = False
    term_group_sent: bool = False
    kill_main_sent: bool = False
    kill_group_sent: bool = False
    sigkill_timer_active: bool = False
    child_alive: bool = True
    grandchild_alive: bool = True
    closed: bool = False
    outcome: str = "running"  # running / success / finished / aborted

    file_size: int = 0
    file_phase: str = "idle"  # idle / reading / terminal
    file_position: int = 0
    file_retained: int = 0
    file_rejected: bool = False
    file_accepted: bool = False
    file_handle_open: bool = False


CLI_INITIAL = CliState(mode="start")


def _begin_cli_kill(state: CliState, reason: str, mutation: CliMutation) -> CliState:
    if state.term_main_sent:
        return replace(state, termination_reason=state.termination_reason or reason)
    group = mutation != "kill-group-skipped"
    return replace(
        state,
        termination_reason=reason,
        term_main_sent=True,
        term_group_sent=group,
        sigkill_timer_active=True,
    )


def _emit_cli_chunk(state: CliState, stream: str, size: int, mutation: CliMutation) -> CliState:
    observed_before = state.out_observed if stream == "stdout" else state.err_observed
    retained_before = state.out_retained if stream == "stdout" else state.err_retained
    backing_before = state.out_backing if stream == "stdout" else state.err_backing
    room = max(0, CLI_CAP - observed_before)
    copied = min(size, room)
    backing = copied
    if copied and mutation == "output-copy-shares-large-chunk":
        backing = size
    observed = observed_before + size
    retained = retained_before + copied
    overflows = observed > CLI_CAP

    if stream == "stdout":
        next_state = replace(
            state,
            out_index=state.out_index + 1,
            out_observed=observed,
            out_retained=retained,
            out_backing=backing_before + backing,
            out_overflow=state.out_overflow or overflows,
        )
    else:
        next_state = replace(
            state,
            err_index=state.err_index + 1,
            err_observed=observed,
            err_retained=retained,
            err_backing=backing_before + backing,
            err_overflow=state.err_overflow or overflows,
        )
    if overflows:
        reason = "stdout-cap" if stream == "stdout" else "stderr-cap"
        next_state = replace(next_state, truncated=True)
        if mutation != "overflow-marks-truncated-without-kill":
            next_state = _begin_cli_kill(next_state, reason, mutation)
        else:
            next_state = replace(next_state, termination_reason=reason)
    return next_state


def cli_lifecycle_steps(state: CliState, mutation: CliMutation) -> Iterable[tuple[str, CliState]]:
    if not state.closed:
        if state.scenario == "external-abort" and not state.termination_reason and state.child_alive:
            yield "the external cancellation half of AbortSignal.any fires and runCli terminates the process tree", _begin_cli_kill(
                state, "external-abort", mutation
            )
        if state.scenario == "timeout" and not state.termination_reason and state.child_alive:
            yield "the engine timeout half of AbortSignal.any fires and runCli terminates the process tree", _begin_cli_kill(
                state, "timeout", mutation
            )

        if state.out_index < len(state.out_chunks):
            size = state.out_chunks[state.out_index]
            next_state = _emit_cli_chunk(state, "stdout", size, mutation)
            action = f"stdout chunk of {size} bytes arrives; the retained slice is copied before storage"
            if mutation == "output-copy-shares-large-chunk":
                action = "mutation: stdout retains a subarray view that keeps the whole network chunk backing store"
            if next_state.out_overflow and mutation == "overflow-marks-truncated-without-kill":
                action = "mutation: stdout overflow sets truncated but does not terminate the child"
            yield action, next_state

        if state.err_index < len(state.err_chunks):
            size = state.err_chunks[state.err_index]
            next_state = _emit_cli_chunk(state, "stderr", size, mutation)
            action = f"stderr chunk of {size} bytes arrives; the retained slice is copied before storage"
            if mutation == "output-copy-shares-large-chunk":
                action = "mutation: stderr retains a subarray view that keeps the whole network chunk backing store"
            if next_state.err_overflow and mutation == "overflow-marks-truncated-without-kill":
                action = "mutation: stderr overflow sets truncated but does not terminate the child"
            yield action, next_state

    if state.term_main_sent and state.child_alive:
        yield "the direct child exits after SIGTERM while its descendant may keep running", replace(
            state, child_alive=False
        )
    if state.term_group_sent and state.grandchild_alive:
        yield "the process-group grandchild exits after SIGTERM", replace(state, grandchild_alive=False)

    if state.sigkill_timer_active:
        group = mutation != "kill-group-skipped"
        yield "the five-second escalation timer fires SIGKILL at the direct child and its process group", replace(
            state,
            kill_main_sent=True,
            kill_group_sent=state.kill_group_sent or group,
            sigkill_timer_active=False,
        )

    if state.kill_main_sent and state.child_alive:
        yield "the direct child cannot survive SIGKILL", replace(state, child_alive=False)
    if state.kill_group_sent and state.grandchild_alive:
        yield "the process-group grandchild cannot survive SIGKILL", replace(state, grandchild_alive=False)

    if not state.term_main_sent and state.child_alive and not state.closed:
        yield "the direct child exits naturally before any cancellation or output overflow", replace(
            state, child_alive=False
        )

    if not state.child_alive and not state.closed:
        final_group_kill = bool(state.termination_reason) and mutation != "kill-group-skipped"
        action = "the direct child closes; because termination was requested, close first delivers the final group SIGKILL"
        if state.termination_reason and mutation == "kill-group-skipped":
            action = "mutation: the direct child closes after termination without any group SIGKILL"
        outcome = "aborted" if state.termination_reason in ("external-abort", "timeout") else "finished"
        if not state.termination_reason:
            outcome = "success"
        yield action, replace(
            state,
            closed=True,
            outcome=outcome,
            sigkill_timer_active=False,
            kill_main_sent=state.kill_main_sent,
            kill_group_sent=state.kill_group_sent or final_group_kill,
        )


def cli_file_steps(state: CliState, mutation: CliMutation) -> Iterable[tuple[str, CliState]]:
    if state.file_phase == "idle":
        yield "open the Codex last-message file for bounded reading", replace(
            state, file_phase="reading", file_handle_open=True
        )
        return
    if state.file_phase != "reading":
        return

    if mutation == "output-file-read-unbounded":
        yield "mutation: readFile loads the complete Codex output file before any size decision", replace(
            state,
            file_phase="terminal",
            file_position=state.file_size,
            file_retained=state.file_size,
            file_accepted=True,
            file_handle_open=False,
        )
        return

    if state.file_position >= state.file_size:
        yield "EOF arrives before the cap, so the small output file is accepted", replace(
            state,
            file_phase="terminal",
            file_accepted=True,
            file_handle_open=False,
        )
        return

    for amount in (1, 3):
        remaining = state.file_size - state.file_position
        probe_room = CLI_FILE_CAP + 1 - state.file_retained
        copied = min(amount, remaining, probe_room)
        if copied <= 0:
            continue
        position = state.file_position + copied
        retained = state.file_retained + copied
        if retained > CLI_FILE_CAP:
            yield "the looped bounded read crosses MAX_REPLY_BYTES and rejects without reading to EOF", replace(
                state,
                file_phase="terminal",
                file_position=position,
                file_retained=retained,
                file_rejected=True,
                file_handle_open=False,
            )
        else:
            yield f"a short file read contributes {copied} bytes and the loop continues", replace(
                state,
                file_position=position,
                file_retained=retained,
            )


def cli_steps(state: CliState, mutation: CliMutation) -> Iterable[tuple[str, CliState]]:
    if state.mode == "start":
        for engine in CLI_ENGINES:
            yield f"enter {engine} spawn configuration", replace(state, mode="spawn", engine=engine)
        chunks = (4, 6, 4)
        for scenario in ("stdout-overflow", "stderr-overflow", "external-abort", "timeout", "clean"):
            yield f"enter CLI lifecycle scenario {scenario}", replace(
                state,
                mode="lifecycle",
                scenario=scenario,
                out_chunks=chunks if scenario == "stdout-overflow" else (),
                err_chunks=chunks if scenario == "stderr-overflow" else (),
            )
        for size in (5, 12):
            yield f"enter Codex output file of {size} bytes", replace(
                state, mode="output-file", file_size=size
            )
        return

    if state.mode == "spawn":
        if not state.spawn_done:
            shell = mutation == "shell-true"
            detached = mutation != "detached-disabled"
            action = "spawn passes argv directly with shell:false and detached:true on POSIX"
            if shell:
                action = "mutation: spawn enables shell:true"
            elif not detached:
                action = "mutation: spawn disables the POSIX detached process group"
            yield action, replace(state, spawn_done=True, shell_used=shell, detached=detached)
        return

    if state.mode == "lifecycle":
        yield from cli_lifecycle_steps(state, mutation)
        return
    yield from cli_file_steps(state, mutation)


def cli_spawn_never_uses_shell(state: CliState) -> bool:
    if state.mode != "spawn" or not state.spawn_done:
        return True
    return not state.shell_used


def posix_cli_spawn_is_detached_process_group(state: CliState) -> bool:
    if state.mode != "spawn" or not state.spawn_done or state.platform == "win32":
        return True
    return state.detached


def abort_or_timeout_terminates_direct_child_and_group(state: CliState) -> bool:
    if state.mode != "lifecycle" or state.termination_reason not in ("external-abort", "timeout"):
        return True
    return state.term_main_sent and state.term_group_sent


def output_overflow_terminates_direct_child_and_group(state: CliState) -> bool:
    if state.mode != "lifecycle" or not (state.out_overflow or state.err_overflow):
        return True
    return state.term_main_sent and state.term_group_sent


def sigkill_escalation_stays_armed_until_fired_or_close(state: CliState) -> bool:
    if state.mode != "lifecycle" or not state.term_main_sent or state.closed:
        return True
    if state.kill_main_sent or not state.child_alive:
        return True
    return state.sigkill_timer_active


def close_after_termination_delivers_fatal_group_signal(state: CliState) -> bool:
    if state.mode != "lifecycle" or not state.closed or not state.termination_reason:
        return True
    return state.kill_group_sent


def no_terminated_close_leaves_live_descendant_without_sigkill(state: CliState) -> bool:
    if state.mode != "lifecycle" or not state.closed or not state.termination_reason:
        return True
    return not state.grandchild_alive or state.kill_group_sent


def retained_output_and_backing_never_exceed_cap_per_stream(state: CliState) -> bool:
    if state.mode != "lifecycle":
        return True
    return (
        state.out_retained <= CLI_CAP
        and state.err_retained <= CLI_CAP
        and state.out_backing <= CLI_CAP
        and state.err_backing <= CLI_CAP
    )


def oversize_codex_output_is_rejected_before_full_retention(state: CliState) -> bool:
    if state.mode != "output-file" or state.file_size <= CLI_FILE_CAP or state.file_phase != "terminal":
        return True
    return state.file_rejected and not state.file_accepted and state.file_retained < state.file_size


def fmt_cli(state: CliState) -> str:
    if state.mode == "spawn":
        return (
            f"mode=spawn, engine={state.engine}, shell={state.shell_used}, "
            f"detached={state.detached}, platform={state.platform}"
        )
    if state.mode == "lifecycle":
        return (
            f"mode=lifecycle, scenario={state.scenario}, out=(obs={state.out_observed},ret={state.out_retained},back={state.out_backing}), "
            f"err=(obs={state.err_observed},ret={state.err_retained},back={state.err_backing}), "
            f"term={state.termination_reason or '-'}, TERM=({state.term_main_sent},{state.term_group_sent}), "
            f"KILL=({state.kill_main_sent},{state.kill_group_sent}), timer={state.sigkill_timer_active}, "
            f"alive=({state.child_alive},{state.grandchild_alive}), closed={state.closed}, outcome={state.outcome}"
        )
    if state.mode == "output-file":
        return (
            f"mode=output-file, size={state.file_size}, phase={state.file_phase}, pos={state.file_position}, "
            f"retained={state.file_retained}, accepted={state.file_accepted}, rejected={state.file_rejected}"
        )
    return f"mode={state.mode}"


# ── Trigger cursor retention, bounded seen set, request ids, and Gmail reads ─

TRIGGER_MAX_SEEN = 500
TRIGGER_GMAIL_CAP = 1024 * 1024


@dataclass(frozen=True)
class TriggerState:
    mode: str  # start / cursor / seen / request / gmail

    cursor_scenario: str = ""  # rate-limit / queue-full
    cursor_phase: str = "idle"  # idle / evaluate-first / updated / terminal
    cursor: str = "h0"
    event_seen: bool = False
    event_evals: int = 0
    first_withheld: bool = False
    event_seen_at_withhold: bool = False
    cursor_advanced_with_withheld: bool = False

    seen_count: int = 0
    seen_working_count: int = 0
    seen_round: int = 0
    seen_collecting: bool = False

    request_index: int = 0
    request_entries: tuple[tuple[str, str, str, str], ...] = ()  # trigger, event, canonical, id

    gmail_shape: str = ""
    gmail_phase: str = "idle"  # idle / headers / reading / terminal
    gmail_chunk_index: int = 0
    gmail_streamed: int = 0
    gmail_retained: int = 0
    gmail_too_large: bool = False
    gmail_parse_attempted: bool = False
    gmail_accepted: bool = False
    gmail_cancelled: bool = False


TRIGGER_INITIAL = TriggerState(mode="start")
REQUEST_PAIRS = (
    ("ab", "c"),
    ("a", "bc"),
    ("t" * 64, "alpha-" + "x" * 100),
    ("t" * 64, "alpha-" + "y" * 100),
)


def trigger_cursor_steps(state: TriggerState, mutation: TriggerMutation) -> Iterable[tuple[str, TriggerState]]:
    if state.cursor_phase == "idle":
        yield "the first Gmail poll lists one unseen event at history h0 with candidate cursor h1", replace(
            state, cursor_phase="evaluate-first", event_evals=1
        )
        return
    if state.cursor_phase == "evaluate-first":
        if state.cursor_scenario == "rate-limit":
            seen = mutation == "rate-limit-marks-seen"
            action = "the hourly rate limit stops processing before enqueue; the event is left unseen"
            if seen:
                action = "mutation: the rate-limited event is incorrectly marked seen"
        else:
            seen = False
            action = "the approval queue returns full; the event is left unseen and processing stops"
        yield action, replace(
            state,
            cursor_phase="updated",
            event_seen=seen,
            first_withheld=True,
            event_seen_at_withhold=seen,
        )
        return
    if state.cursor_phase == "updated":
        advanced = mutation == "full-advances-cursor" and state.cursor_scenario == "queue-full"
        yield "the trigger state update persists the dedupe set and decides whether last_history_id may advance", replace(
            state,
            cursor_phase="repoll",
            cursor="h1" if advanced else "h0",
            cursor_advanced_with_withheld=advanced,
        )
        return
    if state.cursor_phase == "repoll":
        reevaluated = False
        if state.cursor == "h0" and not state.event_seen:
            reevaluated = True
        action = "the next poll at the retained cursor lists and re-evaluates the withheld event"
        if state.cursor == "h1":
            action = "mutation: the next poll starts at h1, so the withheld event is absent"
        elif state.event_seen:
            action = "mutation: the event is already marked seen, so the next poll skips it"
        yield action, replace(
            state,
            cursor_phase="terminal",
            event_evals=state.event_evals + (1 if reevaluated else 0),
            event_seen=state.event_seen or reevaluated,
        )


def trigger_seen_steps(state: TriggerState, mutation: TriggerMutation) -> Iterable[tuple[str, TriggerState]]:
    batches = (180, 180, 180)
    if state.seen_round >= len(batches):
        return
    if not state.seen_collecting:
        count = batches[state.seen_round]
        yield f"long-run poll {state.seen_round + 1} accepts {count} distinct event keys into the working seen list", replace(
            state,
            seen_collecting=True,
            seen_working_count=state.seen_count + count,
        )
        return
    persisted = state.seen_working_count if mutation == "seen-slice-removed" else min(
        state.seen_working_count, TRIGGER_MAX_SEEN
    )
    action = "the state update stores seen_ids.slice(-MAX_SEEN_IDS)"
    if mutation == "seen-slice-removed":
        action = "mutation: the seen_ids slice is removed and the persisted list grows without the 500-entry cap"
    yield action, replace(
        state,
        seen_collecting=False,
        seen_count=persisted,
        seen_working_count=0,
        seen_round=state.seen_round + 1,
    )


def _request_id_for(trigger: str, event: str, mutation: TriggerMutation) -> tuple[str, str]:
    if mutation == "requestid-nul-separator-removed":
        canonical = f"{trigger}{event}"
    else:
        canonical = f"{trigger}\0{event}"
    if mutation == "requestid-prefix-truncated":
        return canonical, f"trig-{trigger}:{event}"[:61]
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:56]
    return canonical, f"trig-{digest}"


def trigger_request_steps(state: TriggerState, mutation: TriggerMutation) -> Iterable[tuple[str, TriggerState]]:
    if state.request_index >= len(REQUEST_PAIRS):
        return
    trigger, event = REQUEST_PAIRS[state.request_index]
    canonical, request_id = _request_id_for(trigger, event, mutation)
    action = "triggerRequestId hashes triggerId NUL eventId with SHA-256 before the 56-hex-digit prefix"
    if mutation == "requestid-nul-separator-removed":
        action = "mutation: triggerRequestId removes the NUL separator before hashing"
    elif mutation == "requestid-prefix-truncated":
        action = "mutation: request ids are made by simple string concatenation and prefix truncation"
    yield action, replace(
        state,
        request_index=state.request_index + 1,
        request_entries=state.request_entries + ((trigger, event, canonical, request_id),),
    )


def _gmail_chunks(shape: str) -> tuple[int, ...]:
    return {
        "small": (600_000, 300_000),
        "declared-oversize": (600_000, 500_000),
        "stream-oversize": (600_000, 500_000),
    }[shape]


def _gmail_declared(shape: str) -> int:
    return {
        "small": 7,
        "declared-oversize": TRIGGER_GMAIL_CAP + 1,
        "stream-oversize": -1,
    }[shape]


def trigger_gmail_steps(state: TriggerState, mutation: TriggerMutation) -> Iterable[tuple[str, TriggerState]]:
    if state.gmail_phase == "idle":
        yield "gmailGet receives response headers and invokes readJsonResponseBounded at the default cap", replace(
            state,
            gmail_phase="headers",
        )
        return
    if state.gmail_phase == "headers":
        declared = _gmail_declared(state.gmail_shape)
        if declared > TRIGGER_GMAIL_CAP and mutation != "gmail-json-boundary-removed":
            yield "the declared Gmail response length exceeds the cap, so the body is cancelled before parsing", replace(
                state,
                gmail_phase="terminal",
                gmail_too_large=True,
                gmail_cancelled=True,
            )
            return
        yield "the response enters the streaming JSON reader", replace(state, gmail_phase="reading")
        return
    if state.gmail_phase == "reading":
        chunks = _gmail_chunks(state.gmail_shape)
        if state.gmail_chunk_index < len(chunks):
            size = chunks[state.gmail_chunk_index]
            streamed = state.gmail_streamed + size
            overflows = streamed > TRIGGER_GMAIL_CAP
            if overflows and mutation != "gmail-json-boundary-removed":
                yield "the cumulative Gmail stream crosses the cap, so the overflowing chunk is rejected before JSON.parse", replace(
                    state,
                    gmail_phase="terminal",
                    gmail_chunk_index=state.gmail_chunk_index + 1,
                    gmail_streamed=streamed,
                    gmail_too_large=True,
                    gmail_cancelled=True,
                )
                return
            retained = state.gmail_retained + size
            action = "a Gmail response chunk is retained inside the JSON reader cap"
            if overflows:
                action = "mutation: gmailGet bypasses readJsonResponseBounded and retains an over-cap chunk"
            yield action, replace(
                state,
                gmail_chunk_index=state.gmail_chunk_index + 1,
                gmail_streamed=streamed,
                gmail_retained=retained,
            )
            return
        yield "the bounded Gmail response reaches EOF and JSON.parse runs", replace(
            state,
            gmail_phase="terminal",
            gmail_parse_attempted=True,
            gmail_accepted=True,
        )


def trigger_steps(state: TriggerState, mutation: TriggerMutation) -> Iterable[tuple[str, TriggerState]]:
    if state.mode == "start":
        for scenario in ("rate-limit", "queue-full"):
            yield f"enter trigger cursor interruption {scenario}", replace(
                state, mode="cursor", cursor_scenario=scenario
            )
        yield "enter a 540-event long-run seen_ids retention scenario", replace(state, mode="seen")
        yield "enter adversarial trigger/event request-id corpus", replace(state, mode="request")
        for shape in ("small", "declared-oversize", "stream-oversize"):
            yield f"enter Gmail trigger response shape {shape}", replace(
                state, mode="gmail", gmail_shape=shape
            )
        return
    if state.mode == "cursor":
        yield from trigger_cursor_steps(state, mutation)
        return
    if state.mode == "seen":
        yield from trigger_seen_steps(state, mutation)
        return
    if state.mode == "request":
        yield from trigger_request_steps(state, mutation)
        return
    yield from trigger_gmail_steps(state, mutation)


def interrupted_event_is_not_marked_seen_at_withhold(state: TriggerState) -> bool:
    if state.mode != "cursor" or not state.first_withheld:
        return True
    return not state.event_seen_at_withhold


def interrupted_event_does_not_advance_history_cursor(state: TriggerState) -> bool:
    if state.mode != "cursor" or not state.first_withheld:
        return True
    return not state.cursor_advanced_with_withheld


def withheld_event_is_reevaluated_before_terminal_state(state: TriggerState) -> bool:
    if state.mode != "cursor" or state.cursor_phase != "terminal" or not state.first_withheld:
        return True
    return state.event_evals >= 2


def persisted_seen_ids_never_exceed_five_hundred(state: TriggerState) -> bool:
    if state.mode != "seen":
        return True
    return state.seen_count <= TRIGGER_MAX_SEEN


def request_hash_input_contains_nul_separator(state: TriggerState) -> bool:
    if state.mode != "request":
        return True
    return all("\0" in canonical for _trigger, _event, canonical, _request_id in state.request_entries)


def distinct_request_inputs_never_collide_in_finite_adversarial_corpus(state: TriggerState) -> bool:
    if state.mode != "request":
        return True
    ids = [request_id for _t, _e, _canonical, request_id in state.request_entries]
    return len(ids) == len(set(ids))


def request_ids_have_trig_prefix_and_56_hex_digits(state: TriggerState) -> bool:
    if state.mode != "request":
        return True
    return all(re.fullmatch(r"trig-[0-9a-f]{56}", request_id) for _t, _e, _c, request_id in state.request_entries)


def oversize_gmail_json_is_never_parsed_or_accepted(state: TriggerState) -> bool:
    if state.mode != "gmail" or state.gmail_shape == "small" or state.gmail_phase != "terminal":
        return True
    return state.gmail_too_large and not state.gmail_parse_attempted and not state.gmail_accepted


def retained_gmail_json_never_exceeds_cap(state: TriggerState) -> bool:
    if state.mode != "gmail":
        return True
    return state.gmail_retained <= TRIGGER_GMAIL_CAP


def fmt_trigger(state: TriggerState) -> str:
    if state.mode == "cursor":
        return (
            f"mode=cursor, scenario={state.cursor_scenario}, phase={state.cursor_phase}, cursor={state.cursor}, "
            f"seen={state.event_seen}, evals={state.event_evals}, withheld={state.first_withheld}, "
            f"seenAtWithhold={state.event_seen_at_withhold}, advanced={state.cursor_advanced_with_withheld}"
        )
    if state.mode == "seen":
        return (
            f"mode=seen, round={state.seen_round}, count={state.seen_count}, "
            f"working={state.seen_working_count}, collecting={state.seen_collecting}"
        )
    if state.mode == "request":
        return f"mode=request, index={state.request_index}, entries={state.request_entries}"
    if state.mode == "gmail":
        return (
            f"mode=gmail, shape={state.gmail_shape}, phase={state.gmail_phase}, streamed={state.gmail_streamed}, "
            f"retained={state.gmail_retained}, tooLarge={state.gmail_too_large}, parsed={state.gmail_parse_attempted}, "
            f"accepted={state.gmail_accepted}, cancelled={state.gmail_cancelled}"
        )
    return f"mode={state.mode}"


# ── HTTP engine and Gmail connector bounded responses ───────────────────────

HUB_JSON_CAP = 1024 * 1024
ENGINE_REPLY_CAP = 64 * 1024
GMAIL_LIST_CAP = 1024 * 1024
GMAIL_MESSAGE_CAP = 8 * 1024 * 1024
GMAIL_ATTACHMENT_RESPONSE_CAP = 8 * 1024 * 1024
GMAIL_ATTACHMENT_ENCODED_CAP = 7 * 1024 * 1024
GMAIL_ATTACHMENT_DECODED_CAP = 5 * 1024 * 1024


@dataclass(frozen=True)
class HttpState:
    mode: str  # start / engine / connector

    engine_kind: str = ""
    response_shape: str = ""
    engine_phase: str = "idle"  # idle / headers / reading / extract / terminal
    json_chunk_index: int = 0
    json_streamed: int = 0
    json_retained: int = 0
    json_parse_attempted: bool = False
    json_accepted: bool = False
    too_large_encountered: bool = False
    too_large_raised: bool = False
    too_large_swallowed: bool = False
    terminal_error: str = ""
    reply_bytes: int = 0
    replacement_inflation: bool = False
    terminal_success: bool = False

    connector_shape: str = ""
    connector_stage: str = "idle"  # idle / list / message / attachment-response / attachment-check / terminal
    connector_retained: int = 0
    connector_cap: int = 0
    connector_oversize_json_accepted: bool = False
    connector_encoded_len: int = 0
    connector_decoded_len: int = 0
    connector_rejected: bool = False
    connector_accepted: bool = False


HTTP_INITIAL = HttpState(mode="start")
ENGINE_KINDS = ("openai-compatible", "webhook", "http-model")
ENGINE_JSON_CHUNKS = (600_000, 500_000)


def _engine_shape_declared(shape: str) -> int:
    return HUB_JSON_CAP + 1 if shape == "declared-oversize-json" else -1


def _engine_shape_chunks(shape: str) -> tuple[int, ...]:
    if shape in ("declared-oversize-json", "stream-oversize-json"):
        return ENGINE_JSON_CHUNKS
    return (700_000,)


def _raw_reply_bytes(shape: str) -> int:
    if shape == "ascii-oversize-reply":
        return 70 * 1024
    if shape == "unicode-boundary-reply":
        return 65_542
    return 100


def _truncated_reply(shape: str, mutation: HttpMutation) -> tuple[int, bool]:
    raw = _raw_reply_bytes(shape)
    if mutation == "truncate-skipped":
        return raw, False
    if shape == "unicode-boundary-reply":
        if mutation == "truncate-splits-utf8":
            return ENGINE_REPLY_CAP + 1, True
        return 65_534, False
    return min(raw, ENGINE_REPLY_CAP), False


def http_engine_steps(state: HttpState, mutation: HttpMutation) -> Iterable[tuple[str, HttpState]]:
    if state.engine_phase == "idle":
        yield f"{state.engine_kind} receives response headers", replace(state, engine_phase="headers")
        return
    if state.engine_phase == "headers":
        declared = _engine_shape_declared(state.response_shape)
        if declared > HUB_JSON_CAP and mutation != "json-boundary-removed":
            yield "the declared JSON length exceeds 1 MiB and HubResponseTooLargeError leaves the engine boundary", replace(
                state,
                engine_phase="terminal",
                too_large_encountered=True,
                too_large_raised=True,
                terminal_error="too_large",
            )
            return
        yield "the response enters the streaming bounded JSON reader", replace(state, engine_phase="reading")
        return
    if state.engine_phase == "reading":
        chunks = _engine_shape_chunks(state.response_shape)
        if state.json_chunk_index < len(chunks):
            size = chunks[state.json_chunk_index]
            streamed = state.json_streamed + size
            overflows = streamed > HUB_JSON_CAP
            if overflows and mutation != "json-boundary-removed":
                if mutation == "too-large-error-swallowed":
                    yield "mutation: the engine catches HubResponseTooLargeError and turns it into an ordinary parse failure", replace(
                        state,
                        engine_phase="terminal",
                        json_chunk_index=state.json_chunk_index + 1,
                        json_streamed=streamed,
                        too_large_encountered=True,
                        too_large_raised=True,
                        too_large_swallowed=True,
                        terminal_error="parse-error",
                    )
                    return
                yield "the cumulative JSON stream exceeds 1 MiB and HubResponseTooLargeError leaves the engine boundary", replace(
                    state,
                    engine_phase="terminal",
                    json_chunk_index=state.json_chunk_index + 1,
                    json_streamed=streamed,
                    too_large_encountered=True,
                    too_large_raised=True,
                    terminal_error="too_large",
                )
                return
            retained = state.json_retained + size
            action = "a JSON response chunk is retained inside the streaming cap"
            if overflows:
                action = "mutation: the JSON boundary is removed and an over-cap chunk enters the parser buffer"
            yield action, replace(
                state,
                json_chunk_index=state.json_chunk_index + 1,
                json_streamed=streamed,
                json_retained=retained,
            )
            return
        yield "the bounded JSON body reaches EOF and the expected text field is extracted", replace(
            state,
            engine_phase="extract",
            json_parse_attempted=True,
            json_accepted=True,
        )
        return
    if state.engine_phase == "extract":
        reply_bytes, inflated = _truncated_reply(state.response_shape, mutation)
        action = "truncateUtf8Bytes returns the longest valid UTF-8 prefix within the 64 KiB engine cap"
        if mutation == "truncate-skipped":
            action = "mutation: truncateUtf8Bytes is skipped"
        elif mutation == "truncate-splits-utf8":
            action = "mutation: truncation splits a UTF-8 sequence and replacement-character expansion crosses the cap"
        yield action, replace(
            state,
            engine_phase="terminal",
            reply_bytes=reply_bytes,
            replacement_inflation=inflated,
            terminal_success=True,
        )


def _connector_over_encoded(shape: str) -> bool:
    return shape == "attachment-encoded-oversize"


def http_connector_steps(state: HttpState, mutation: HttpMutation) -> Iterable[tuple[str, HttpState]]:
    if state.connector_stage == "idle":
        yield "the Gmail receipt connector starts with messages.list", replace(state, connector_stage="list")
        return

    response_stages = {
        "list": ("list-oversize", GMAIL_LIST_CAP, "message"),
        "message": ("message-oversize", GMAIL_MESSAGE_CAP, "attachment-response"),
        "attachment-response": ("attachment-json-oversize", GMAIL_ATTACHMENT_RESPONSE_CAP, "attachment-check"),
    }
    if state.connector_stage in response_stages:
        oversize_shape, cap, next_stage = response_stages[state.connector_stage]
        oversized = state.connector_shape == oversize_shape
        bounded = mutation != "gmail-json-boundary-removed"
        if oversized and bounded:
            yield f"the Gmail {state.connector_stage} JSON response crosses its endpoint cap and is rejected before parsing", replace(
                state,
                connector_stage="terminal",
                connector_cap=cap,
                connector_retained=cap,
                connector_rejected=True,
            )
            return
        retained = cap + 1 if oversized else 100
        action = f"the Gmail {state.connector_stage} JSON response is parsed inside its endpoint cap"
        if oversized:
            action = f"mutation: the Gmail {state.connector_stage} JSON endpoint cap is removed"
        yield action, replace(
            state,
            connector_stage=next_stage,
            connector_cap=cap,
            connector_retained=retained,
            connector_oversize_json_accepted=state.connector_oversize_json_accepted or oversized,
        )
        return

    if state.connector_stage == "attachment-check":
        encoded = GMAIL_ATTACHMENT_ENCODED_CAP + 1 if _connector_over_encoded(state.connector_shape) else 1024
        decoded = GMAIL_ATTACHMENT_DECODED_CAP + 1 if state.connector_shape == "attachment-decoded-oversize" else 768
        if encoded > GMAIL_ATTACHMENT_ENCODED_CAP and mutation != "gmail-attachment-cap-skipped":
            yield "the encoded attachment length exceeds 7 MiB and is hard-rejected before decoding or hashing", replace(
                state,
                connector_stage="terminal",
                connector_encoded_len=encoded,
                connector_decoded_len=0,
                connector_rejected=True,
            )
            return
        if decoded > GMAIL_ATTACHMENT_DECODED_CAP:
            yield "the decoded attachment bytes exceed 5 MiB and are hard-rejected before hashing", replace(
                state,
                connector_stage="terminal",
                connector_encoded_len=encoded,
                connector_decoded_len=decoded,
                connector_rejected=True,
            )
            return
        action = "the attachment passes encoded and decoded byte caps before hashing"
        if _connector_over_encoded(state.connector_shape):
            action = "mutation: the Gmail 7 MiB encoded attachment cap is skipped"
        yield action, replace(
            state,
            connector_stage="terminal",
            connector_encoded_len=encoded,
            connector_decoded_len=decoded,
            connector_accepted=True,
        )


def http_steps(state: HttpState, mutation: HttpMutation) -> Iterable[tuple[str, HttpState]]:
    if state.mode == "start":
        for kind in ENGINE_KINDS:
            for shape in (
                "small-valid",
                "declared-oversize-json",
                "stream-oversize-json",
                "ascii-oversize-reply",
                "unicode-boundary-reply",
            ):
                yield f"enter {kind} response shape {shape}", replace(
                    state, mode="engine", engine_kind=kind, response_shape=shape
                )
        for shape in (
            "small",
            "list-oversize",
            "message-oversize",
            "attachment-json-oversize",
            "attachment-encoded-oversize",
            "attachment-decoded-oversize",
        ):
            yield f"enter Gmail receipt connector shape {shape}", replace(
                state, mode="connector", connector_shape=shape
            )
        return
    if state.mode == "engine":
        yield from http_engine_steps(state, mutation)
        return
    yield from http_connector_steps(state, mutation)


def _engine_oversize_never_parsed(kind: str):
    def predicate(state: HttpState) -> bool:
        if state.mode != "engine" or state.engine_kind != kind:
            return True
        if state.response_shape not in ("declared-oversize-json", "stream-oversize-json"):
            return True
        if state.engine_phase != "terminal":
            return True
        return not state.json_parse_attempted and not state.json_accepted and not state.terminal_success
    return predicate


def too_large_errors_propagate_out_of_http_engines(state: HttpState) -> bool:
    if state.mode != "engine" or not state.too_large_encountered:
        return True
    return state.too_large_raised and not state.too_large_swallowed and state.terminal_error == "too_large"


def retained_engine_json_never_exceeds_one_mib(state: HttpState) -> bool:
    if state.mode != "engine":
        return True
    return state.json_retained <= HUB_JSON_CAP


def successful_http_engine_replies_never_exceed_64_kib(state: HttpState) -> bool:
    if state.mode != "engine" or not state.terminal_success:
        return True
    return state.reply_bytes <= ENGINE_REPLY_CAP


def truncation_never_introduces_replacement_character_inflation(state: HttpState) -> bool:
    if state.mode != "engine" or not state.terminal_success:
        return True
    return not state.replacement_inflation


def oversize_gmail_connector_json_is_never_accepted(state: HttpState) -> bool:
    if state.mode != "connector":
        return True
    return not state.connector_oversize_json_accepted


def gmail_json_retention_never_exceeds_the_active_endpoint_cap(state: HttpState) -> bool:
    if state.mode != "connector" or state.connector_cap == 0:
        return True
    return state.connector_retained <= state.connector_cap


def encoded_gmail_attachment_never_exceeds_seven_mib_on_success(state: HttpState) -> bool:
    if state.mode != "connector" or not state.connector_accepted:
        return True
    return state.connector_encoded_len <= GMAIL_ATTACHMENT_ENCODED_CAP


def decoded_gmail_attachment_never_exceeds_five_mib_on_success(state: HttpState) -> bool:
    if state.mode != "connector" or not state.connector_accepted:
        return True
    return state.connector_decoded_len <= GMAIL_ATTACHMENT_DECODED_CAP


def fmt_http(state: HttpState) -> str:
    if state.mode == "engine":
        return (
            f"mode=engine, kind={state.engine_kind}, shape={state.response_shape}, phase={state.engine_phase}, "
            f"json=(streamed={state.json_streamed},retained={state.json_retained},parsed={state.json_parse_attempted}), "
            f"tooLarge=(seen={state.too_large_encountered},raised={state.too_large_raised},swallowed={state.too_large_swallowed}), "
            f"replyBytes={state.reply_bytes}, inflated={state.replacement_inflation}, success={state.terminal_success}"
        )
    if state.mode == "connector":
        return (
            f"mode=connector, shape={state.connector_shape}, stage={state.connector_stage}, "
            f"retained={state.connector_retained}/{state.connector_cap}, oversizeAccepted={state.connector_oversize_json_accepted}, "
            f"encoded={state.connector_encoded_len}, decoded={state.connector_decoded_len}, "
            f"rejected={state.connector_rejected}, accepted={state.connector_accepted}"
        )
    return f"mode={state.mode}"


# ── Harness registration ────────────────────────────────────────────────────


def _cli_check(invariant: str, predicate, mutation: CliMutation = "none"):
    return bfs_check(
        model=CLI_MODEL if mutation == "none" else f"{CLI_MODEL}/{mutation}",
        invariant=invariant,
        initial=(CLI_INITIAL,),
        successors=lambda state: cli_steps(state, mutation),
        holds=predicate,
    )


def _trigger_check(invariant: str, predicate, mutation: TriggerMutation = "none"):
    return bfs_check(
        model=TRIGGER_MODEL if mutation == "none" else f"{TRIGGER_MODEL}/{mutation}",
        invariant=invariant,
        initial=(TRIGGER_INITIAL,),
        successors=lambda state: trigger_steps(state, mutation),
        holds=predicate,
    )


def _http_check(invariant: str, predicate, mutation: HttpMutation = "none"):
    return bfs_check(
        model=HTTP_MODEL if mutation == "none" else f"{HTTP_MODEL}/{mutation}",
        invariant=invariant,
        initial=(HTTP_INITIAL,),
        successors=lambda state: http_steps(state, mutation),
        holds=predicate,
    )


CLI_SPECS = (
    ("every CLI engine child is spawned through argv with shell disabled", cli_spawn_never_uses_shell),
    ("every non-Windows CLI engine child is detached into its own process group", posix_cli_spawn_is_detached_process_group),
    ("external abort and engine timeout send SIGTERM to both the direct child and its process group", abort_or_timeout_terminates_direct_child_and_group),
    ("stdout or stderr overflow sends SIGTERM to both the direct child and its process group", output_overflow_terminates_direct_child_and_group),
    ("SIGKILL escalation remains armed until it fires or the direct child closes", sigkill_escalation_stays_armed_until_fired_or_close),
    ("closing a terminated direct child delivers the final fatal signal to its process group", close_after_termination_delivers_fatal_group_signal),
    ("a terminated close never leaves a live descendant that has not received SIGKILL", no_terminated_close_leaves_live_descendant_without_sigkill),
    ("retained stdout and stderr bytes and backing storage never exceed the per-stream cap", retained_output_and_backing_never_exceed_cap_per_stream),
    ("an oversized Codex output file is rejected before it is fully retained", oversize_codex_output_is_rejected_before_full_retention),
)

TRIGGER_SPECS = (
    ("rate-limited or queue-full interrupted events are not marked seen while withheld", interrupted_event_is_not_marked_seen_at_withhold),
    ("rate-limited or queue-full interruption never advances last_history_id", interrupted_event_does_not_advance_history_cursor),
    ("a withheld event is re-evaluated before the terminal state of the next poll", withheld_event_is_reevaluated_before_terminal_state),
    ("persisted seen_ids never exceed MAX_SEEN_IDS in a long run", persisted_seen_ids_never_exceed_five_hundred),
    ("trigger request hash input contains the NUL separator", request_hash_input_contains_nul_separator),
    ("distinct trigger/event inputs never collide in the finite adversarial corpus", distinct_request_inputs_never_collide_in_finite_adversarial_corpus),
    ("trigger request ids have the trig- prefix and exactly 56 hexadecimal digest digits", request_ids_have_trig_prefix_and_56_hex_digits),
    ("oversize Gmail trigger JSON is never parsed or accepted", oversize_gmail_json_is_never_parsed_or_accepted),
    ("retained Gmail trigger JSON bytes never exceed the reader cap", retained_gmail_json_never_exceeds_cap),
)

HTTP_SPECS = (
    ("OpenAI-compatible oversize JSON is never parsed or accepted", _engine_oversize_never_parsed("openai-compatible")),
    ("webhook oversize JSON is never parsed or accepted", _engine_oversize_never_parsed("webhook")),
    ("legacy http-model oversize JSON is never parsed or accepted", _engine_oversize_never_parsed("http-model")),
    ("HubResponseTooLargeError propagates out of HTTP engines instead of being swallowed", too_large_errors_propagate_out_of_http_engines),
    ("retained HTTP engine JSON bytes never exceed the 1 MiB streaming cap", retained_engine_json_never_exceeds_one_mib),
    ("successful HTTP engine replies never exceed the 64 KiB output cap", successful_http_engine_replies_never_exceed_64_kib),
    ("UTF-8 truncation never introduces replacement-character expansion", truncation_never_introduces_replacement_character_inflation),
    ("oversize Gmail connector JSON is never accepted", oversize_gmail_connector_json_is_never_accepted),
    ("Gmail connector JSON retention never exceeds the active endpoint cap", gmail_json_retention_never_exceeds_the_active_endpoint_cap),
    ("successful Gmail receipt attachments never exceed the 7 MiB encoded cap", encoded_gmail_attachment_never_exceeds_seven_mib_on_success),
    ("successful Gmail receipt attachments never exceed the 5 MiB decoded cap", decoded_gmail_attachment_never_exceeds_five_mib_on_success),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_cli_check(name, predicate), fmt_cli, "proved") for name, predicate in CLI_SPECS]
        checks.extend((_trigger_check(name, predicate), fmt_trigger, "proved") for name, predicate in TRIGGER_SPECS)
        checks.extend((_http_check(name, predicate), fmt_http, "proved") for name, predicate in HTTP_SPECS)
        return checks

    cli_variants = (
        (
            "shell-true",
            "mutation enabling shell:true violates the direct-argv process boundary",
            cli_spawn_never_uses_shell,
        ),
        (
            "detached-disabled",
            "mutation disabling detached prevents creation of an independent POSIX process group",
            posix_cli_spawn_is_detached_process_group,
        ),
        (
            "kill-group-skipped",
            "mutation skipping killGroup lets a terminated descendant remain alive without SIGKILL",
            no_terminated_close_leaves_live_descendant_without_sigkill,
        ),
        (
            "overflow-marks-truncated-without-kill",
            "mutation marking over-cap output without killing the process tree skips termination",
            output_overflow_terminates_direct_child_and_group,
        ),
        (
            "output-copy-shares-large-chunk",
            "mutation retaining subarray slices keeps oversized chunk backing storage alive",
            retained_output_and_backing_never_exceed_cap_per_stream,
        ),
        (
            "output-file-read-unbounded",
            "mutation reading the Codex output file without a bound fully retains oversized output",
            oversize_codex_output_is_rejected_before_full_retention,
        ),
    )
    trigger_variants = (
        (
            "full-advances-cursor",
            "mutation advancing last_history_id while the queue is full loses the withheld event",
            interrupted_event_does_not_advance_history_cursor,
        ),
        (
            "rate-limit-marks-seen",
            "mutation marking a rate-limited event seen prevents its required re-evaluation",
            interrupted_event_is_not_marked_seen_at_withhold,
        ),
        (
            "seen-slice-removed",
            "mutation removing seen_ids.slice(-MAX_SEEN_IDS) grows the dedupe state beyond 500 entries",
            persisted_seen_ids_never_exceed_five_hundred,
        ),
        (
            "requestid-nul-separator-removed",
            "mutation removing the NUL separator makes concatenation-ambiguous events collide",
            distinct_request_inputs_never_collide_in_finite_adversarial_corpus,
        ),
        (
            "requestid-prefix-truncated",
            "mutation using simple concatenation and prefix truncation makes long distinct events collide",
            distinct_request_inputs_never_collide_in_finite_adversarial_corpus,
        ),
        (
            "gmail-json-boundary-removed",
            "mutation bypassing readJsonResponseBounded parses over-cap Gmail JSON",
            oversize_gmail_json_is_never_parsed_or_accepted,
        ),
    )
    http_variants = (
        (
            "json-boundary-removed",
            "mutation removing readJsonResponseBounded retains and parses over-cap HTTP engine JSON",
            _engine_oversize_never_parsed("openai-compatible"),
        ),
        (
            "too-large-error-swallowed",
            "mutation swallowing HubResponseTooLargeError converts the hard bound into an ordinary parse failure",
            too_large_errors_propagate_out_of_http_engines,
        ),
        (
            "truncate-skipped",
            "mutation skipping truncateUtf8Bytes returns a reply above the 64 KiB engine cap",
            successful_http_engine_replies_never_exceed_64_kib,
        ),
        (
            "truncate-splits-utf8",
            "mutation splitting UTF-8 at the byte cap introduces replacement-character expansion",
            truncation_never_introduces_replacement_character_inflation,
        ),
        (
            "gmail-json-boundary-removed",
            "mutation removing the Gmail JSON endpoint cap accepts an oversize response",
            oversize_gmail_connector_json_is_never_accepted,
        ),
        (
            "gmail-attachment-cap-skipped",
            "mutation skipping the 7 MiB encoded attachment cap accepts oversized attachment data",
            encoded_gmail_attachment_never_exceeds_seven_mib_on_success,
        ),
    )

    checks = []
    for mutation, invariant, predicate in cli_variants:
        checks.append((_cli_check(invariant, predicate, mutation), fmt_cli, "counterexample"))
    for mutation, invariant, predicate in trigger_variants:
        checks.append((_trigger_check(invariant, predicate, mutation), fmt_trigger, "counterexample"))
    for mutation, invariant, predicate in http_variants:
        checks.append((_http_check(invariant, predicate, mutation), fmt_http, "counterexample"))
    return checks
