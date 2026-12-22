"""Model 25 — xmtp-member attachment containment, terminal removal, and task dedupe.

Grounding (real code, Wave 76B on origin/main 963d13d):

- ``roomTextForProcessing`` accepts only the human ``text`` field of a valid
  inline ``MAPRA1|`` control frame.  ``MAPRA1C|`` chunk frames, malformed
  frames, wrong-version frames, and oversize frames produce no room text at
  all: ``workers/xmtp-member/src/roomText.ts``.
- The room runtime uses that extracted text before inbox capture, model
  dispatch, or trigger processing, and a textless attachment is only claimed as
  handled: ``workers/xmtp-member/src/runtime/roomEvents.ts``.  The standalone
  bridge applies the same extraction before its inbound file, stdout bridge,
  wake webhook, or ``--exec`` child process: ``workers/xmtp-member/src/bot-bridge.ts``.
- CLI failures write structured diagnostics with stdout/stderr byte counts, not
  output text: ``workers/xmtp-member/src/engines/cliEngines.ts``.  The helper
  supervisor does not pass member stdout/stderr through to service logs and
  persists only byte counts in diagnostics: ``workers/xmtp-member/src/helper/seats.ts``.
  Trigger poll failures are recorded as closed classifications because raw
  connector errors can echo mail text, queries, or tokens:
  ``workers/xmtp-member/src/triggers.ts``.
- Bound-group liveness is terminal once the exact local XMTP ``inboxId`` is
  removed, once a previously active group becomes inactive/missing, or once a
  never-observed group exhausts its join grace period:
  ``workers/xmtp-member/src/groupUpdates.ts``,
  ``workers/xmtp-member/src/runtime/startMember.ts``, and
  ``workers/xmtp-member/src/runtime/roomConnection.ts``.  The terminal latch
  starts a clean shutdown whose process exit is zero.
- After the terminal latch, room events return before member lookup, history
  restoration returns before synchronization, and inactive-group sends throw
  before the wire write.  The XMTP stream supervisor serializes restart
  backoff and accepts no start after stop:
  ``workers/xmtp-member/src/runtime/roomEvents.ts``,
  ``workers/xmtp-member/src/runtime/roomConnection.ts``, and
  ``workers/xmtp-member/src/runtime/streamRestart.ts``.  The helper treats
  child exit code 0 as clean and bounds consecutive crash restarts:
  ``workers/xmtp-member/src/helper/seats.ts``.
- Inbound task execution is claimed as ``inbound-task:<request_id>`` in the
  durable encrypted room inbox before the model runs:
  ``workers/xmtp-member/src/runtime/startMember.ts`` and
  ``workers/xmtp-member/src/handleEnvelope.ts``.

Finite scope: four small state machines keep the proof fast and readable.
The attachment machine covers one instance of each frame shape and one failure
of each diagnostic path.  The terminal machine covers one bound group, one
in-flight inbound event, one stream restart, and the terminal latch.  The
helper machine covers consecutive unstable child crashes; stable-run reset is
outside this finite scope.  The task machine covers one request id, three
deliveries, and two process restarts.  Room-inbox retention eviction is outside
this finite scope because the proved boundary is the durable claim itself.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

AttachmentMutation = Literal[
    "none",
    "inline-control-frame-forwarded",
    "chunked-ciphertext-forwarded",
    "malformed-frame-fails-open",
    "oversized-frame-fails-open",
    "chunked-frame-cached",
    "cli-diagnostic-logs-raw-output",
    "helper-output-persisted-raw",
    "trigger-error-message-persisted",
]
TerminalMutation = Literal[
    "none",
    "self-removal-uses-loose-inbox-match",
    "terminal-events-still-read-members",
    "terminal-restore-still-syncs",
    "terminal-send-still-writes",
    "missing-grace-skipped",
    "stream-start-after-stop",
]
HelperMutation = Literal[
    "none",
    "helper-restarts-exit-zero",
    "helper-crash-restarts-unbounded",
]
TaskMutation = Literal[
    "none",
    "claim-skipped",
    "claim-memory-only",
    "execute-before-durable-claim",
]

ATTACHMENT_MODEL = "worker-attachment-log-containment"
TERMINAL_MODEL = "worker-terminal-removal-and-task-dedupe/terminal-fence"
HELPER_MODEL = "worker-terminal-removal-and-task-dedupe/helper-restart-policy"
TASK_MODEL = "worker-terminal-removal-and-task-dedupe/inbound-task-dedupe"


# ── Attachment frames and diagnostic containment ───────────────────────────


FRAME_KINDS = (
    "inline-valid",
    "inline-malformed",
    "inline-oversized",
    "chunked-ciphertext",
)


@dataclass(frozen=True)
class AttachmentContainmentState:
    frames_seen: frozenset[str]
    frame: str  # none | one of FRAME_KINDS
    extracted: str  # none | human-text | empty | raw-control | raw-chunk
    inbox_key: bool
    inbox_ciphertext: bool
    prompt_key: bool
    prompt_ciphertext: bool
    bridge_key: bool
    bridge_ciphertext: bool
    invalid_text_crossed: bool
    chunk_cached: bool
    cli_stage: str  # idle | produced | diagnosed
    cli_raw_stdout_persisted: bool
    cli_raw_stderr_persisted: bool
    helper_stage: str  # idle | produced | diagnosed
    helper_raw_stdout_persisted: bool
    helper_raw_stderr_persisted: bool
    trigger_stage: str  # idle | failed | recorded
    trigger_raw_error_persisted: bool


ATTACHMENT_INITIAL = AttachmentContainmentState(
    frames_seen=frozenset(),
    frame="none",
    extracted="none",
    inbox_key=False,
    inbox_ciphertext=False,
    prompt_key=False,
    prompt_ciphertext=False,
    bridge_key=False,
    bridge_ciphertext=False,
    invalid_text_crossed=False,
    chunk_cached=False,
    cli_stage="idle",
    cli_raw_stdout_persisted=False,
    cli_raw_stderr_persisted=False,
    helper_stage="idle",
    helper_raw_stdout_persisted=False,
    helper_raw_stderr_persisted=False,
    trigger_stage="idle",
    trigger_raw_error_persisted=False,
)


def _real_extraction(frame: str) -> str:
    if frame == "inline-valid":
        return "human-text"
    return "empty"


def _extraction(frame: str, mutation: AttachmentMutation) -> str:
    if mutation == "inline-control-frame-forwarded" and frame == "inline-valid":
        return "raw-control"
    if mutation == "chunked-ciphertext-forwarded" and frame == "chunked-ciphertext":
        return "raw-chunk"
    if mutation == "malformed-frame-fails-open" and frame == "inline-malformed":
        return "raw-control"
    if mutation == "oversized-frame-fails-open" and frame == "inline-oversized":
        return "raw-control"
    return _real_extraction(frame)


def attachment_steps(
    state: AttachmentContainmentState,
    mutation: AttachmentMutation,
) -> Iterable[tuple[str, AttachmentContainmentState]]:
    # Ingress is deliberately one frame at a time.  This makes the extraction
    # boundary explicit: raw control material may exist at the untrusted input
    # boundary, but only the extracted classification can be published onward.
    if state.frame == "none":
        for frame in FRAME_KINDS:
            if frame not in state.frames_seen:
                yield f"ingress receives one {frame} attachment frame", replace(
                    state,
                    frame=frame,
                    frames_seen=state.frames_seen | {frame},
                )

    elif state.extracted == "none":
        extracted = _extraction(state.frame, mutation)
        cache_chunk = (
            mutation == "chunked-frame-cached"
            and state.frame == "chunked-ciphertext"
        )
        label = f"attachment boundary extracts {extracted} from {state.frame}"
        if extracted.startswith("raw-"):
            label = f"mutation: attachment boundary forwards {state.frame} as {extracted}"
        if cache_chunk:
            label = "mutation: chunk frame ciphertext is cached for later reassembly"
        yield label, replace(
            state,
            extracted=extracted,
            chunk_cached=state.chunk_cached or cache_chunk,
        )

    else:
        raw_control = state.extracted == "raw-control"
        raw_chunk = state.extracted == "raw-chunk"
        carries_key = raw_control
        carries_ciphertext = raw_control or raw_chunk
        bad_text = raw_control or raw_chunk
        label = f"publish extracted {state.extracted} to inbox, prompt, and bridge consumers"
        yield label, replace(
            state,
            frame="none",
            extracted="none",
            inbox_key=state.inbox_key or carries_key,
            inbox_ciphertext=state.inbox_ciphertext or carries_ciphertext,
            prompt_key=state.prompt_key or carries_key,
            prompt_ciphertext=state.prompt_ciphertext or carries_ciphertext,
            bridge_key=state.bridge_key or carries_key,
            bridge_ciphertext=state.bridge_ciphertext or carries_ciphertext,
            invalid_text_crossed=state.invalid_text_crossed or bad_text,
        )

    # CLI stdout/stderr necessarily exist in process memory while the child
    # runs.  The persistent diagnostic boundary is separate and stores only
    # structured metadata plus byte counts in the real implementation.
    if state.cli_stage == "idle":
        yield "CLI child exits after producing plaintext stdout and stderr in memory", replace(
            state, cli_stage="produced",
        )
    elif state.cli_stage == "produced":
        raw = mutation == "cli-diagnostic-logs-raw-output"
        label = "CLI failure diagnostic stores byte counts and a closed error code"
        if raw:
            label = "mutation: CLI failure diagnostic writes raw stdout and stderr"
        yield label, replace(
            state,
            cli_stage="diagnosed",
            cli_raw_stdout_persisted=state.cli_raw_stdout_persisted or raw,
            cli_raw_stderr_persisted=state.cli_raw_stderr_persisted or raw,
        )

    # The helper supervisor similarly may look at a bounded in-memory tail for
    # classification, but its durable diagnostic event contains byte counts.
    if state.helper_stage == "idle":
        yield "member child writes plaintext stdout and stderr toward the helper pipe", replace(
            state, helper_stage="produced",
        )
    elif state.helper_stage == "produced":
        raw = mutation == "helper-output-persisted-raw"
        label = "helper diagnostic stores output byte counts without forwarding child output"
        if raw:
            label = "mutation: helper persists raw child stdout and stderr"
        yield label, replace(
            state,
            helper_stage="diagnosed",
            helper_raw_stdout_persisted=state.helper_raw_stdout_persisted or raw,
            helper_raw_stderr_persisted=state.helper_raw_stderr_persisted or raw,
        )

    # Trigger failures cross a persistence boundary too.  Raw connector errors
    # may contain email text, queries, or tokens, so only a closed class is stored.
    if state.trigger_stage == "idle":
        yield "trigger connector fails with a raw error containing external content", replace(
            state, trigger_stage="failed",
        )
    elif state.trigger_stage == "failed":
        raw = mutation == "trigger-error-message-persisted"
        label = "trigger failure ledger stores a closed error classification"
        if raw:
            label = "mutation: trigger failure ledger stores the raw connector error"
        yield label, replace(
            state,
            trigger_stage="recorded",
            trigger_raw_error_persisted=state.trigger_raw_error_persisted or raw,
        )


def attachment_key_never_crosses_consumer_boundary(state: AttachmentContainmentState) -> bool:
    return not (state.inbox_key or state.prompt_key or state.bridge_key)


def attachment_ciphertext_never_crosses_consumer_boundary(state: AttachmentContainmentState) -> bool:
    return not (state.inbox_ciphertext or state.prompt_ciphertext or state.bridge_ciphertext)


def invalid_attachment_frames_never_contribute_text(state: AttachmentContainmentState) -> bool:
    return not state.invalid_text_crossed


def chunk_ciphertext_is_never_cached_for_reassembly(state: AttachmentContainmentState) -> bool:
    return not state.chunk_cached


def diagnostics_never_persist_raw_stdout_or_stderr(state: AttachmentContainmentState) -> bool:
    return not (
        state.cli_raw_stdout_persisted
        or state.cli_raw_stderr_persisted
        or state.helper_raw_stdout_persisted
        or state.helper_raw_stderr_persisted
    )


def trigger_failures_use_closed_error_classes(state: AttachmentContainmentState) -> bool:
    return not state.trigger_raw_error_persisted


def fmt_attachment(state: AttachmentContainmentState) -> str:
    frames = ",".join(sorted(state.frames_seen)) or "none"
    return (
        f"frames={frames}, frame={state.frame}, extracted={state.extracted}, "
        f"inboxKey={state.inbox_key}, inboxCt={state.inbox_ciphertext}, "
        f"promptKey={state.prompt_key}, promptCt={state.prompt_ciphertext}, "
        f"bridgeKey={state.bridge_key}, bridgeCt={state.bridge_ciphertext}, "
        f"invalidText={state.invalid_text_crossed}, chunkCached={state.chunk_cached}, "
        f"cli={state.cli_stage}, cliRawOut={state.cli_raw_stdout_persisted}, "
        f"cliRawErr={state.cli_raw_stderr_persisted}, helper={state.helper_stage}, "
        f"helperRawOut={state.helper_raw_stdout_persisted}, helperRawErr={state.helper_raw_stderr_persisted}, "
        f"trigger={state.trigger_stage}, triggerRaw={state.trigger_raw_error_persisted}"
    )


def _attachment_check(invariant: str, predicate, mutation: AttachmentMutation = "none"):
    model = ATTACHMENT_MODEL if mutation == "none" else f"{ATTACHMENT_MODEL}/{mutation}"
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(ATTACHMENT_INITIAL,),
        successors=lambda state: attachment_steps(state, mutation),
        holds=predicate,
    )


# ── Bound-group terminal fence and stream restart ──────────────────────────


UPDATE_KINDS = (
    "exact-self-removed",
    "other-inbox-removed",
    "self-added",
    "malformed-removed-shape",
)
MISSING_GRACE_CHECKS = 2


@dataclass(frozen=True)
class TerminalFenceState:
    updates_seen: frozenset[str]
    observed_active: bool
    missing_checks: int
    terminal: bool
    terminal_reason: str  # none | exact-self-removal | loose-update | missing-grace | missing-after-active
    false_positive_terminal: bool
    premature_missing_terminal: bool
    event_stage: str  # none | arrived | admitted | ready
    member_reads_after_terminal: int
    history_syncs_after_terminal: int
    sends_after_terminal: int
    shutdown: str  # running | stopping | exited-zero
    stream: str  # running | backoff | stopped
    stream_stop_requested: bool
    stream_starts_after_stop: int


TERMINAL_INITIAL = TerminalFenceState(
    updates_seen=frozenset(),
    observed_active=False,
    missing_checks=0,
    terminal=False,
    terminal_reason="none",
    false_positive_terminal=False,
    premature_missing_terminal=False,
    event_stage="none",
    member_reads_after_terminal=0,
    history_syncs_after_terminal=0,
    sends_after_terminal=0,
    shutdown="running",
    stream="running",
    stream_stop_requested=False,
    stream_starts_after_stop=0,
)


def terminal_steps(
    state: TerminalFenceState,
    mutation: TerminalMutation,
) -> Iterable[tuple[str, TerminalFenceState]]:
    # XMTP group-update content is untrusted.  Only an entry in removedInboxes
    # whose inboxId is exactly the local installation id may terminate the room.
    if not state.terminal:
        for update in UPDATE_KINDS:
            if update in state.updates_seen:
                continue
            seen = state.updates_seen | {update}
            exact = update == "exact-self-removed"
            loose_hit = mutation == "self-removal-uses-loose-inbox-match"
            if exact or loose_hit:
                false_positive = not exact
                label = "exact local inboxId removal latches the active group terminal"
                if false_positive:
                    label = f"mutation: {update} is loosely mistaken for self removal"
                yield label, replace(
                    state,
                    updates_seen=seen,
                    terminal=True,
                    terminal_reason="exact-self-removal" if exact else "loose-update",
                    false_positive_terminal=state.false_positive_terminal or false_positive,
                )
            else:
                yield f"untrusted {update} update is not a self removal", replace(
                    state, updates_seen=seen,
                )

    # restoreInbox is the low-frequency group-liveness probe.  A group observed
    # active once and then absent is terminal immediately; a never-seen group
    # gets the finite join grace period first.  In the real model no probe is
    # entered after terminal at all.
    if not state.terminal:
        yield "restore observes the bound group active and synchronizes history", replace(
            state,
            observed_active=True,
            missing_checks=0,
        )
        next_missing = state.missing_checks + 1
        if state.observed_active:
            yield "restore finds a previously active bound group missing and latches terminal", replace(
                state,
                missing_checks=next_missing,
                terminal=True,
                terminal_reason="missing-after-active",
            )
        elif mutation == "missing-grace-skipped":
            yield "mutation: first missing observation skips the join grace period", replace(
                state,
                missing_checks=next_missing,
                terminal=True,
                terminal_reason="missing-grace",
                premature_missing_terminal=True,
            )
        elif next_missing >= MISSING_GRACE_CHECKS:
            yield "join grace is exhausted for a never-observed bound group", replace(
                state,
                missing_checks=next_missing,
                terminal=True,
                terminal_reason="missing-grace",
            )
        else:
            yield "first missing observation starts the bounded join grace period", replace(
                state, missing_checks=next_missing,
            )
    elif mutation == "terminal-restore-still-syncs":
        yield "mutation: restore enters conversation/history synchronization after terminal", replace(
            state,
            history_syncs_after_terminal=state.history_syncs_after_terminal + 1,
        )

    # One inbound event is enough to model the ordering race: terminal can
    # latch before admission, after admission, or before the final wire send.
    if state.event_stage == "none":
        yield "a bound-group message event arrives", replace(state, event_stage="arrived")
    elif state.event_stage == "arrived":
        if state.terminal and mutation != "terminal-events-still-read-members":
            yield "terminal bound-group event is dropped before member lookup", replace(
                state, event_stage="none",
            )
        else:
            after_terminal = state.terminal
            label = "admission reads current group members before processing"
            if after_terminal:
                label = "mutation: terminal bound-group event still reads group members"
            yield label, replace(
                state,
                event_stage="admitted",
                member_reads_after_terminal=state.member_reads_after_terminal + int(after_terminal),
            )
    elif state.event_stage == "admitted":
        yield "model processing finishes and prepares one outbound response", replace(
            state, event_stage="ready",
        )
    elif state.event_stage == "ready":
        if state.terminal and mutation != "terminal-send-still-writes":
            yield "terminal/inactive group gate rejects the final wire send", replace(
                state, event_stage="none",
            )
        else:
            after_terminal = state.terminal
            label = "wire send completes for the admitted response"
            if after_terminal:
                label = "mutation: terminal group still writes a message to XMTP"
            yield label, replace(
                state,
                event_stage="none",
                sends_after_terminal=state.sends_after_terminal + int(after_terminal),
            )

    # The terminal latch is idempotent and begins the same clean shutdown path
    # as seat removal.  Its process exit is zero rather than a crash restart.
    if state.terminal and state.shutdown == "running":
        yield "terminal latch starts clean worker shutdown and stops stream supervision", replace(
            state,
            shutdown="stopping",
            stream_stop_requested=True,
        )
    if state.shutdown == "stopping":
        yield "clean worker shutdown finishes with process exit code 0", replace(
            state, shutdown="exited-zero",
        )

    # Stream errors are serialized through one supervised backoff.  Stop both
    # cancels a pending backoff sleep and prevents a later start.
    if state.stream == "running" and not state.stream_stop_requested:
        yield "XMTP stream error enters one supervised backoff", replace(
            state, stream="backoff",
        )
    elif state.stream == "backoff":
        if state.stream_stop_requested:
            if mutation == "stream-start-after-stop":
                yield "mutation: pending stream backoff starts the stream after shutdown stop", replace(
                    state,
                    stream="running",
                    stream_starts_after_stop=state.stream_starts_after_stop + 1,
                )
            else:
                yield "stream supervisor stop cancels the pending backoff without starting", replace(
                    state, stream="stopped",
                )
        else:
            yield "supervised stream backoff completes and the stream starts once", replace(
                state, stream="running",
            )
    elif state.stream == "running" and state.stream_stop_requested:
        yield "stream supervisor stop ends the active stream", replace(
            state, stream="stopped",
        )


def non_self_update_never_causes_terminal(state: TerminalFenceState) -> bool:
    return not state.false_positive_terminal


def terminal_never_reads_group_members(state: TerminalFenceState) -> bool:
    return state.member_reads_after_terminal == 0


def terminal_never_syncs_history(state: TerminalFenceState) -> bool:
    return state.history_syncs_after_terminal == 0


def terminal_never_sends_messages(state: TerminalFenceState) -> bool:
    return state.sends_after_terminal == 0


def never_seen_group_gets_full_join_grace(state: TerminalFenceState) -> bool:
    return not state.premature_missing_terminal


def stopped_stream_never_starts_again(state: TerminalFenceState) -> bool:
    return state.stream_starts_after_stop == 0


def fmt_terminal(state: TerminalFenceState) -> str:
    updates = ",".join(sorted(state.updates_seen)) or "none"
    return (
        f"updates={updates}, observed={state.observed_active}, missing={state.missing_checks}, "
        f"terminal={state.terminal}/{state.terminal_reason}, falsePositive={state.false_positive_terminal}, "
        f"premature={state.premature_missing_terminal}, event={state.event_stage}, "
        f"memberAfterT={state.member_reads_after_terminal}, syncAfterT={state.history_syncs_after_terminal}, "
        f"sendAfterT={state.sends_after_terminal}, shutdown={state.shutdown}, stream={state.stream}, "
        f"streamStop={state.stream_stop_requested}, streamStartsAfterStop={state.stream_starts_after_stop}"
    )


def _terminal_check(invariant: str, predicate, mutation: TerminalMutation = "none"):
    model = TERMINAL_MODEL if mutation == "none" else f"{TERMINAL_MODEL}/{mutation}"
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(TERMINAL_INITIAL,),
        successors=lambda state: terminal_steps(state, mutation),
        holds=predicate,
    )


# ── Helper child restart policy ────────────────────────────────────────────


HELPER_MAX_FAILURES = 5
HELPER_MAX_CONSECUTIVE_CRASH_RESTARTS = HELPER_MAX_FAILURES - 1


@dataclass(frozen=True)
class HelperRestartState:
    child: str  # running | exited-zero | stopped | crashed | backoff | exhausted
    failures: int
    restarts: int
    restart_after_exit_zero: bool


HELPER_INITIAL = HelperRestartState(
    child="running",
    failures=0,
    restarts=0,
    restart_after_exit_zero=False,
)


def helper_steps(
    state: HelperRestartState,
    mutation: HelperMutation,
) -> Iterable[tuple[str, HelperRestartState]]:
    if state.child == "running":
        yield "member child exits cleanly with code 0 after terminal shutdown", replace(
            state, child="exited-zero",
        )
        yield "member child exits nonzero before becoming stable", replace(
            state, child="crashed",
        )
    elif state.child == "exited-zero":
        if mutation == "helper-restarts-exit-zero":
            yield "mutation: helper schedules a restart for clean exit code 0", replace(
                state,
                child="backoff",
                restart_after_exit_zero=True,
            )
        else:
            yield "helper treats exit code 0 as a clean stopped seat", replace(
                state, child="stopped",
            )
    elif state.child == "crashed":
        failures = state.failures + 1
        if mutation != "helper-crash-restarts-unbounded" and failures >= HELPER_MAX_FAILURES:
            yield "helper exhausts the consecutive crash restart budget and stays crashed", replace(
                state,
                child="exhausted",
                failures=failures,
            )
        else:
            label = "helper schedules the next bounded exponential crash restart"
            if mutation == "helper-crash-restarts-unbounded":
                label = "mutation: helper schedules another crash restart without a bound"
            yield label, replace(
                state,
                child="backoff",
                failures=failures,
            )
    elif state.child == "backoff":
        yield "helper restart backoff completes and the member child starts", replace(
            state,
            child="running",
            restarts=state.restarts + 1,
        )


def clean_exit_zero_is_never_restarted(state: HelperRestartState) -> bool:
    return not state.restart_after_exit_zero


def consecutive_crash_restarts_are_bounded(state: HelperRestartState) -> bool:
    return state.restarts <= HELPER_MAX_CONSECUTIVE_CRASH_RESTARTS


def fmt_helper(state: HelperRestartState) -> str:
    return (
        f"child={state.child}, failures={state.failures}, restarts={state.restarts}, "
        f"restartAfterZero={state.restart_after_exit_zero}"
    )


def _helper_check(invariant: str, predicate, mutation: HelperMutation = "none"):
    model = HELPER_MODEL if mutation == "none" else f"{HELPER_MODEL}/{mutation}"
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(HELPER_INITIAL,),
        successors=lambda state: helper_steps(state, mutation),
        holds=predicate,
    )


# ── Durable inbound-task claim across process restart ──────────────────────


TASK_MAX_DELIVERIES = 3
TASK_MAX_RESTARTS = 2


@dataclass(frozen=True)
class TaskDedupeState:
    durable_claim: bool
    volatile_claim: bool
    delivery_stage: str  # none | arrived | volatile-claimed | claimed | executing | executed-unclaimed | duplicate-dropped
    deliveries: int
    executions: int
    crashed: bool
    restarts: int
    execution_before_durable_claim: bool


TASK_INITIAL = TaskDedupeState(
    durable_claim=False,
    volatile_claim=False,
    delivery_stage="none",
    deliveries=0,
    executions=0,
    crashed=False,
    restarts=0,
    execution_before_durable_claim=False,
)


def task_steps(
    state: TaskDedupeState,
    mutation: TaskMutation,
) -> Iterable[tuple[str, TaskDedupeState]]:
    if (
        state.delivery_stage == "none"
        and not state.crashed
        and state.deliveries < TASK_MAX_DELIVERIES
    ):
        deliveries = state.deliveries + 1
        if state.durable_claim or state.volatile_claim:
            yield "redelivered inbound task is dropped as a claimed duplicate", replace(
                state,
                delivery_stage="duplicate-dropped",
                deliveries=deliveries,
            )
        else:
            yield "inbound task request is delivered for its request id", replace(
                state,
                delivery_stage="arrived",
                deliveries=deliveries,
            )

    if state.delivery_stage == "arrived" and not state.crashed:
        if mutation == "claim-skipped":
            yield "mutation: model execution starts without any dedupe claim", replace(
                state,
                delivery_stage="executing",
                executions=state.executions + 1,
                execution_before_durable_claim=True,
            )
        elif mutation == "claim-memory-only":
            yield "mutation: dedupe claim is written only in process memory", replace(
                state,
                delivery_stage="volatile-claimed",
                volatile_claim=True,
            )
        elif mutation == "execute-before-durable-claim":
            yield "mutation: model execution starts before the durable claim write", replace(
                state,
                delivery_stage="executing",
                executions=state.executions + 1,
                execution_before_durable_claim=True,
            )
        else:
            yield "durable inbound-task:<request_id> claim is written before model execution", replace(
                state,
                delivery_stage="claimed",
                durable_claim=True,
            )

    elif state.delivery_stage == "volatile-claimed" and not state.crashed:
        yield "model execution starts after only the volatile claim", replace(
            state,
            delivery_stage="executing",
            executions=state.executions + 1,
            execution_before_durable_claim=True,
        )

    elif state.delivery_stage == "claimed" and not state.crashed:
        yield "model execution starts after the durable claim", replace(
            state,
            delivery_stage="executing",
            executions=state.executions + 1,
        )

    elif state.delivery_stage == "executing" and not state.crashed:
        if mutation == "execute-before-durable-claim" and not state.durable_claim:
            yield "model execution finishes while the durable claim is still unwritten", replace(
                state, delivery_stage="executed-unclaimed",
            )
        else:
            yield "model execution and response processing finish", replace(
                state, delivery_stage="none",
            )

    elif state.delivery_stage == "executed-unclaimed" and not state.crashed:
        yield "mutation: durable claim is written only after model execution", replace(
            state,
            delivery_stage="none",
            durable_claim=True,
        )

    # A crash can intersect any in-flight stage.  Durable claims survive the
    # restart; volatile process memory is lost.  The real claim ordering means
    # a replay is dropped instead of executing the same request again.
    if not state.crashed and state.restarts < TASK_MAX_RESTARTS:
        yield "worker process crashes at the current execution boundary", replace(
            state,
            delivery_stage="none",
            volatile_claim=False,
            crashed=True,
        )
    if state.crashed:
        yield "worker restarts and reloads the durable room-inbox claim set", replace(
            state,
            crashed=False,
            restarts=state.restarts + 1,
        )


def durable_claim_precedes_every_model_execution(state: TaskDedupeState) -> bool:
    return not state.execution_before_durable_claim


def same_request_id_executes_at_most_once_across_restart(state: TaskDedupeState) -> bool:
    return state.executions <= 1


def fmt_task(state: TaskDedupeState) -> str:
    return (
        f"durable={state.durable_claim}, volatile={state.volatile_claim}, stage={state.delivery_stage}, "
        f"deliveries={state.deliveries}, executions={state.executions}, crashed={state.crashed}, "
        f"restarts={state.restarts}, execBeforeClaim={state.execution_before_durable_claim}"
    )


def _task_check(invariant: str, predicate, mutation: TaskMutation = "none"):
    model = TASK_MODEL if mutation == "none" else f"{TASK_MODEL}/{mutation}"
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(TASK_INITIAL,),
        successors=lambda state: task_steps(state, mutation),
        holds=predicate,
    )


# ── Harness registration ───────────────────────────────────────────────────


ATTACHMENT_SPECS = (
    (
        "attachment keys never enter the room inbox, model prompt, or bridge output",
        attachment_key_never_crosses_consumer_boundary,
    ),
    (
        "attachment ciphertext never enters the room inbox, model prompt, or bridge output",
        attachment_ciphertext_never_crosses_consumer_boundary,
    ),
    (
        "malformed, oversized, and chunked attachment frames never contribute room text",
        invalid_attachment_frames_never_contribute_text,
    ),
    (
        "chunked attachment ciphertext is never cached for member-side reassembly",
        chunk_ciphertext_is_never_cached_for_reassembly,
    ),
    (
        "CLI and helper diagnostics never persist raw stdout or stderr plaintext",
        diagnostics_never_persist_raw_stdout_or_stderr,
    ),
    (
        "trigger failure records use closed error classes rather than raw connector errors",
        trigger_failures_use_closed_error_classes,
    ),
)

TERMINAL_SPECS = (
    (
        "only an exact local inboxId removal can terminate the active group",
        non_self_update_never_causes_terminal,
    ),
    (
        "a terminal active group never reads group members again",
        terminal_never_reads_group_members,
    ),
    (
        "a terminal active group never enters history synchronization again",
        terminal_never_syncs_history,
    ),
    (
        "a terminal active group never writes another XMTP message",
        terminal_never_sends_messages,
    ),
    (
        "a never-observed bound group is not terminal before join grace is exhausted",
        never_seen_group_gets_full_join_grace,
    ),
    (
        "a stopped XMTP stream never starts again after worker shutdown",
        stopped_stream_never_starts_again,
    ),
)

HELPER_SPECS = (
    (
        "helper never restarts a member child that exited cleanly with code 0",
        clean_exit_zero_is_never_restarted,
    ),
    (
        "helper consecutive crash restarts are bounded by the five-failure policy",
        consecutive_crash_restarts_are_bounded,
    ),
)

TASK_SPECS = (
    (
        "a durable inbound-task claim precedes every model execution",
        durable_claim_precedes_every_model_execution,
    ),
    (
        "the same inbound task request id executes at most once across restarts",
        same_request_id_executes_at_most_once_across_restart,
    ),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_attachment_check(name, predicate), fmt_attachment, "proved")
            for name, predicate in ATTACHMENT_SPECS
        ]
        checks.extend(
            (_terminal_check(name, predicate), fmt_terminal, "proved")
            for name, predicate in TERMINAL_SPECS
        )
        checks.extend(
            (_helper_check(name, predicate), fmt_helper, "proved")
            for name, predicate in HELPER_SPECS
        )
        checks.extend(
            (_task_check(name, predicate), fmt_task, "proved")
            for name, predicate in TASK_SPECS
        )
        return checks

    attachment_variants = (
        (
            "inline-control-frame-forwarded",
            "mutation forwarding an inline control frame leaks its attachment key",
            attachment_key_never_crosses_consumer_boundary,
        ),
        (
            "chunked-ciphertext-forwarded",
            "mutation forwarding a chunk frame leaks attachment ciphertext",
            attachment_ciphertext_never_crosses_consumer_boundary,
        ),
        (
            "malformed-frame-fails-open",
            "mutation failing open on a malformed frame leaks control-frame text",
            invalid_attachment_frames_never_contribute_text,
        ),
        (
            "oversized-frame-fails-open",
            "mutation failing open on an oversized frame leaks control-frame text",
            invalid_attachment_frames_never_contribute_text,
        ),
        (
            "chunked-frame-cached",
            "mutation caching chunk ciphertext enables later reassembly",
            chunk_ciphertext_is_never_cached_for_reassembly,
        ),
        (
            "cli-diagnostic-logs-raw-output",
            "mutation writing raw CLI output makes diagnostics a plaintext sink",
            diagnostics_never_persist_raw_stdout_or_stderr,
        ),
        (
            "helper-output-persisted-raw",
            "mutation persisting helper child output makes diagnostics a plaintext sink",
            diagnostics_never_persist_raw_stdout_or_stderr,
        ),
        (
            "trigger-error-message-persisted",
            "mutation storing raw trigger errors leaks external content into the ledger",
            trigger_failures_use_closed_error_classes,
        ),
    )
    terminal_variants = (
        (
            "self-removal-uses-loose-inbox-match",
            "mutation loosely matching removal updates terminates on another inbox id",
            non_self_update_never_causes_terminal,
        ),
        (
            "terminal-events-still-read-members",
            "mutation admitting terminal events reads group members after termination",
            terminal_never_reads_group_members,
        ),
        (
            "terminal-restore-still-syncs",
            "mutation entering restore after terminal synchronizes history again",
            terminal_never_syncs_history,
        ),
        (
            "terminal-send-still-writes",
            "mutation bypassing the final inactive gate writes after termination",
            terminal_never_sends_messages,
        ),
        (
            "missing-grace-skipped",
            "mutation skipping the join grace terminates a never-observed group too early",
            never_seen_group_gets_full_join_grace,
        ),
        (
            "stream-start-after-stop",
            "mutation starting after stream stop recreates the shutdown restart loop",
            stopped_stream_never_starts_again,
        ),
    )
    helper_variants = (
        (
            "helper-restarts-exit-zero",
            "mutation restarting clean exit code 0 recreates a stopped worker",
            clean_exit_zero_is_never_restarted,
        ),
        (
            "helper-crash-restarts-unbounded",
            "mutation removing the crash-restart bound exceeds the five-failure policy",
            consecutive_crash_restarts_are_bounded,
        ),
    )
    task_variants = (
        (
            "claim-skipped",
            "mutation skipping the dedupe claim executes before any durable fence",
            durable_claim_precedes_every_model_execution,
        ),
        (
            "claim-memory-only",
            "mutation using memory-only dedupe loses the claim across restart and executes twice",
            same_request_id_executes_at_most_once_across_restart,
        ),
        (
            "execute-before-durable-claim",
            "mutation executing before the durable claim leaves a crash window that executes twice",
            same_request_id_executes_at_most_once_across_restart,
        ),
    )

    checks = []
    for mutation, invariant, predicate in attachment_variants:
        checks.append((_attachment_check(invariant, predicate, mutation), fmt_attachment, "counterexample"))
    for mutation, invariant, predicate in terminal_variants:
        checks.append((_terminal_check(invariant, predicate, mutation), fmt_terminal, "counterexample"))
    for mutation, invariant, predicate in helper_variants:
        checks.append((_helper_check(invariant, predicate, mutation), fmt_helper, "counterexample"))
    for mutation, invariant, predicate in task_variants:
        checks.append((_task_check(invariant, predicate, mutation), fmt_task, "counterexample"))
    return checks
