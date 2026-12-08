"""Model 48 — Wave 103D member consent, stream-restart, and outbox recovery boundaries.

Grounding (real source at origin/main ff98611):

- ``workers/xmtp-member/src/runtime/maintenance.ts`` stores one running consent
  reconciliation promise, returns that promise to overlapping callers, clears it
  in ``finally``, and isolates expiry failure from receipt resend.
- ``workers/xmtp-member/src/runtime/streamRestart.ts`` coalesces concurrent
  stream errors behind one current restart, retries a failed stop after backoff
  without calling start, serializes the queued loop, and computes positive
  capped exponential delays with jitter.
- ``workers/xmtp-member/src/bot-bridge.ts`` reads at most ``maxBytes + 1``
  bytes, treats exactly maxBytes as valid and one beyond it as too large,
  quarantines oversize files with a non-``.txt`` ``.rejected`` suffix, continues
  to later legal files, and sends legal bytes without truncation.

Finite scope: two overlapping consent callers cover the single-flight race; a
third adds no new shape.  The stream environment fails stop a bounded number of
times and then succeeds, because an endless failure has no finite proof state
but the safety ordering is already crossed by one failure.  Outbox order uses
one oversize file followed by one legal file, the exact regression shape.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

CONSENT_MODEL = "consent-lifecycle-singleflight-and-failure-isolation"
STREAM_MODEL = "stream-restart-stop-failure-serial-backoff"
DELAY_MODEL = "stream-restart-delay-positive-capped-exponential"
OUTBOX_MODEL = "member-outbox-bounded-read-and-rejected-quarantine"

ConsentMutation = Literal["none", "no-singleflight", "expiry-failure-aborts"]
StreamMutation = Literal["none", "start-after-stop-failure", "stop-failure-not-retried", "parallel-restart"]
DelayMutation = Literal["none", "uncapped-delay", "zero-delay"]
OutboxMutation = Literal["none", "truncating-read-accepted", "oversized-sent", "reject-aborts-scan", "rejected-suffix-txt"]


# ── Machine 1: consent lifecycle single-flight and failure isolation ──


@dataclass(frozen=True)
class ConsentState:
    expire_fails: bool
    callers_started: int = 0
    active: tuple[str, ...] = ()  # expiry-loaded / expiry-empty / resend-loaded / resend-empty / finish
    max_active: int = 0
    completed_flights: int = 0
    expire_attempts: int = 0
    resend_attempts: int = 0
    receipt_sends: int = 0
    receipt_pending: bool = True


CONSENT_INITIAL = (ConsentState(False), ConsentState(True))


def _progress_entry(entry: str, state: ConsentState, mutation: ConsentMutation) -> tuple[str | None, ConsentState, str]:
    if entry == "finish":
        stage, loaded = "finish", "empty"
    else:
        stage, loaded = entry.rsplit("-", 1)
    if stage == "expiry":
        if state.expire_fails and mutation == "expiry-failure-aborts":
            return None, replace(state, completed_flights=state.completed_flights + 1, expire_attempts=state.expire_attempts + 1), "mutation: expiry failure aborts before receipt resend"
        return f"resend-{loaded}", replace(state, expire_attempts=state.expire_attempts + 1), "expiry failure is caught and receipt resend still runs" if state.expire_fails else "expiry reconciliation finishes and receipt resend runs"
    if stage == "resend":
        sends = state.receipt_sends + (1 if loaded == "loaded" else 0)
        return "finish", replace(state, resend_attempts=state.resend_attempts + 1, receipt_sends=sends), "the persisted receipt is resent at most once by the active reconciliation flight"
    return None, replace(
        state,
        completed_flights=state.completed_flights + 1,
        receipt_pending=False,
    ), "the shared running promise settles and finally clears the single-flight slot"


def _consent_steps(state: ConsentState, mutation: ConsentMutation) -> Iterable[tuple[str, ConsentState]]:
    if state.callers_started < 2:
        if state.active and mutation == "no-singleflight":
            loaded = "loaded" if state.receipt_pending else "empty"
            active = state.active + (f"expiry-{loaded}",)
            yield "mutation: an overlapping caller starts an independent reconciliation flight", replace(
                state,
                callers_started=state.callers_started + 1,
                active=active,
                max_active=max(state.max_active, len(active)),
            )
        elif state.active:
            yield "an overlapping caller receives the already running reconciliation promise", replace(
                state,
                callers_started=state.callers_started + 1,
            )
        else:
            loaded = "loaded" if state.receipt_pending else "empty"
            yield "an idle caller starts the one reconciliation flight", replace(
                state,
                callers_started=state.callers_started + 1,
                active=(f"expiry-{loaded}",),
                max_active=max(state.max_active, 1),
            )
        return

    for index, entry in enumerate(state.active):
        nxt_entry, nxt, action = _progress_entry(entry, state, mutation)
        active = state.active[:index] + state.active[index + 1:]
        if nxt_entry is not None:
            active = active[:index] + (nxt_entry,) + active[index:]
        yield action, replace(nxt, active=active)


def overlapping_consent_reconciliation_callers_share_one_flight(state: ConsentState) -> bool:
    return state.max_active <= 1


def overlapping_reconciliation_never_duplicates_a_persisted_receipt_send(state: ConsentState) -> bool:
    return state.receipt_sends <= 1


def expiry_failure_is_isolated_and_receipt_resend_still_runs(state: ConsentState) -> bool:
    if not state.expire_fails or state.completed_flights == 0:
        return True
    return state.resend_attempts >= state.completed_flights


def fmt_consent(state: ConsentState) -> str:
    return f"consent[calls={state.callers_started}, active={state.active}, max={state.max_active}, resend={state.resend_attempts}, sends={state.receipt_sends}]"


# ── Machine 2: stream stop failure ordering and error coalescing ──


@dataclass(frozen=True)
class StreamState:
    stop_failures: int
    simultaneous_errors: bool = False
    stage: str = "idle"  # idle / stop / backoff / start / terminal
    errors_left: int = 1
    current: bool = False
    stops: int = 0
    starts: int = 0
    stop_failure_reports: int = 0
    successful_stop: bool = False
    parallel_runs: int = 0
    terminal: bool = False
    stream_running: bool = False


STREAM_INITIAL = (
    StreamState(0),
    StreamState(1),
    StreamState(2),
    StreamState(0, simultaneous_errors=True, errors_left=2),
    StreamState(1, simultaneous_errors=True, errors_left=2),
)


def _stream_terminal(state: StreamState, **updates) -> StreamState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _stream_steps(state: StreamState, mutation: StreamMutation) -> Iterable[tuple[str, StreamState]]:
    if state.terminal:
        return
    if state.errors_left and state.current:
        if mutation == "parallel-restart":
            yield "mutation: a second stream error starts an independent restart", replace(
                state,
                errors_left=state.errors_left - 1,
                parallel_runs=state.parallel_runs + 1,
            )
        else:
            yield "a second stream error while one restart is current returns the same promise", replace(
                state,
                errors_left=state.errors_left - 1,
            )
        return
    if state.stage == "idle":
        yield "the first stream error starts the single supervised restart", replace(
            state,
            stage="stop",
            current=True,
            errors_left=state.errors_left - 1,
        )
        return
    if state.stage == "stop":
        failed = state.stops < state.stop_failures
        yield "the supervisor awaits old-stream stop before any start decision", replace(
            state,
            stage="backoff",
            stops=state.stops + 1,
            stop_failure_reports=state.stop_failure_reports + (1 if failed else 0),
            successful_stop=not failed,
        )
        return
    if state.stage == "backoff":
        stop_failed = not state.successful_stop
        if stop_failed:
            if mutation == "start-after-stop-failure":
                yield "mutation: start is called even though stop failed", replace(state, stage="start")
            elif mutation == "stop-failure-not-retried":
                yield "mutation: stop failure is reported but never retried", _stream_terminal(state, stream_running=False)
            else:
                yield "stop failure is reported and queued for another backed-off stop without start", replace(state, stage="stop")
            return
        yield "backoff elapses after a successful stop and only then start may run", replace(state, stage="start")
        return
    if state.stage == "start":
        yield "one new stream starts after the successful stop", _stream_terminal(
            state,
            starts=state.starts + 1,
            stream_running=True,
        )


def stream_start_waits_for_a_successful_stop_after_every_stream_error(state: StreamState) -> bool:
    return state.starts == 0 or state.successful_stop


def failed_stream_stops_are_retried_until_success_before_stream_startup(state: StreamState) -> bool:
    if not state.terminal or state.stop_failure_reports == 0:
        return True
    return state.stream_running and state.successful_stop and state.stops >= state.stop_failure_reports + 1


def simultaneous_stream_errors_coalesce_into_one_supervised_restart(state: StreamState) -> bool:
    return state.parallel_runs == 0


def fmt_stream(state: StreamState) -> str:
    return f"stream[{state.stage}, stops={state.stops}, starts={state.starts}, okstop={state.successful_stop}, parallel={state.parallel_runs}]"


# ── Machine 3: restart delay arithmetic ──


@dataclass(frozen=True)
class DelayState:
    failure: int
    random_key: str
    base: int
    cap: int
    terminal: bool = False
    delay: int = 0


RANDOM_VALUES = {"low": 0.0, "mid": 0.5, "high": 0.999999, "over": 2.0, "under": -1.0}
DELAY_INITIAL = tuple(
    DelayState(failure, random_key, base, 30_000)
    for failure, random_key, base in product((1, 2, 3, 5, 20), RANDOM_VALUES, (1, 1000))
)


def _delay_value(failure: int, random_value: float, base: int, cap: int, mutation: DelayMutation) -> int:
    exponential = base * 2 ** max(0, failure - 1)
    if mutation != "uncapped-delay":
        exponential = min(cap, exponential)
    clamped_random = min(0.999999, max(0, random_value))
    jitter = 0.5 + clamped_random * 0.5
    delay = int(exponential * jitter)
    if mutation == "zero-delay":
        return delay
    return max(1, delay)


def _delay_steps(state: DelayState, mutation: DelayMutation) -> Iterable[tuple[str, DelayState]]:
    if state.terminal:
        return
    delay = _delay_value(state.failure, RANDOM_VALUES[state.random_key], state.base, state.cap, mutation)
    yield "restart delay is exponential clamped jittered positive and capped", replace(state, terminal=True, delay=delay)


def stream_restart_delay_is_positive_capped_and_never_zero(state: DelayState) -> bool:
    if not state.terminal:
        return True
    return 1 <= state.delay <= state.cap


def fmt_delay(state: DelayState) -> str:
    return f"delay[f={state.failure},base={state.base},random={state.random_key},delay={state.delay}]"


# ── Machine 4: bounded outbox reads and quarantine scan ──


@dataclass(frozen=True)
class OutboxState:
    scenario: str  # exact-read / over-read / oversized-then-legal
    stage: str = "read"  # read / scan-oversize / scan-legal / terminal
    terminal: bool = False
    read_ok: bool = False
    too_large: bool = False
    truncated: bool = False
    oversized_sent: bool = False
    quarantined: bool = False
    rejected_matches_txt: bool = False
    scan_continued: bool = False
    legal_sent: bool = False
    legal_exact: bool = False


OUTBOX_INITIAL = (
    OutboxState("exact-read"),
    OutboxState("over-read"),
    OutboxState("oversized-then-legal", stage="scan-oversize"),
)


def _outbox_terminal(state: OutboxState, **updates) -> OutboxState:
    return replace(state, terminal=True, **updates)


def _outbox_steps(state: OutboxState, mutation: OutboxMutation) -> Iterable[tuple[str, OutboxState]]:
    if state.terminal:
        return
    if state.stage == "read":
        exact = state.scenario == "exact-read"
        if mutation == "truncating-read-accepted" and not exact:
            yield "mutation: an over-limit file is truncated and accepted", _outbox_terminal(
                state,
                read_ok=True,
                truncated=True,
            )
            return
        if exact:
            yield "a file at exactly maxBytes is accepted with every byte preserved", _outbox_terminal(state, read_ok=True)
        else:
            yield "a file one byte beyond maxBytes is reported too_large before decode or send", _outbox_terminal(state, too_large=True)
        return
    if state.stage == "scan-oversize":
        if mutation == "oversized-sent":
            yield "mutation: the oversize outbox file is sent to XMTP", replace(state, stage="scan-legal", oversized_sent=True)
            return
        if mutation == "reject-aborts-scan":
            yield "mutation: quarantining one oversize file aborts the rest of the scan", _outbox_terminal(
                state,
                quarantined=True,
            )
            return
        rejected_matches = mutation == "rejected-suffix-txt"
        action = "the oversize file is renamed to a non-.txt .rejected artifact and the scan continues"
        if rejected_matches:
            action = "mutation: the rejected artifact still ends with .txt"
        yield action, replace(
            state,
            stage="scan-legal",
            quarantined=True,
            rejected_matches_txt=rejected_matches,
            scan_continued=True,
        )
        return
    if state.stage == "scan-legal":
        yield "the later legal outbound file is sent byte-for-byte after the quarantine", _outbox_terminal(
            state,
            quarantined=True,
            scan_continued=True,
            legal_sent=True,
            legal_exact=True,
        )


def outbox_reads_accept_exactly_maxbytes_and_never_truncate_successful_text(state: OutboxState) -> bool:
    if not state.terminal or state.scenario == "oversized-then-legal":
        return True
    if state.scenario == "exact-read":
        return state.read_ok and not state.too_large and not state.truncated
    return not state.read_ok and state.too_large and not state.truncated


def oversized_outbox_files_are_quarantined_unsent_and_later_legal_files_still_send(state: OutboxState) -> bool:
    if not state.terminal or state.scenario != "oversized-then-legal":
        return True
    return state.quarantined and not state.oversized_sent and state.scan_continued and state.legal_sent and state.legal_exact


def rejected_outbox_artifacts_no_longer_match_the_txt_scan_or_reprocess(state: OutboxState) -> bool:
    if state.scenario != "oversized-then-legal":
        return True
    return not state.rejected_matches_txt


def fmt_outbox(state: OutboxState) -> str:
    return (
        f"outbox[{state.scenario}/{state.stage}, read={state.read_ok}/{state.too_large}, q={state.quarantined}, "
        f"bigSent={state.oversized_sent}, legal={state.legal_sent}, rejTxt={state.rejected_matches_txt}]"
    )


# ── Harness ──


def _consent_check(invariant: str, predicate, mutation: ConsentMutation = "none"):
    return bfs_check(
        model=CONSENT_MODEL if mutation == "none" else f"{CONSENT_MODEL}/{mutation}",
        invariant=invariant,
        initial=CONSENT_INITIAL,
        successors=lambda state: _consent_steps(state, mutation),
        holds=predicate,
    )


def _stream_check(invariant: str, predicate, mutation: StreamMutation = "none"):
    return bfs_check(
        model=STREAM_MODEL if mutation == "none" else f"{STREAM_MODEL}/{mutation}",
        invariant=invariant,
        initial=STREAM_INITIAL,
        successors=lambda state: _stream_steps(state, mutation),
        holds=predicate,
    )


def _delay_check(invariant: str, predicate, mutation: DelayMutation = "none"):
    return bfs_check(
        model=DELAY_MODEL if mutation == "none" else f"{DELAY_MODEL}/{mutation}",
        invariant=invariant,
        initial=DELAY_INITIAL,
        successors=lambda state: _delay_steps(state, mutation),
        holds=predicate,
    )


def _outbox_check(invariant: str, predicate, mutation: OutboxMutation = "none"):
    return bfs_check(
        model=OUTBOX_MODEL if mutation == "none" else f"{OUTBOX_MODEL}/{mutation}",
        invariant=invariant,
        initial=OUTBOX_INITIAL,
        successors=lambda state: _outbox_steps(state, mutation),
        holds=predicate,
    )


CONSENT_SPECS = (
    ("overlapping consent reconciliation callers share one flight", overlapping_consent_reconciliation_callers_share_one_flight),
    ("overlapping reconciliation never duplicates a persisted receipt send", overlapping_reconciliation_never_duplicates_a_persisted_receipt_send),
    ("expiry failure is isolated and receipt resend still runs", expiry_failure_is_isolated_and_receipt_resend_still_runs),
)

STREAM_SPECS = (
    ("stream start waits for a successful stop after every stream error", stream_start_waits_for_a_successful_stop_after_every_stream_error),
    ("failed stream stops are retried until success before stream startup", failed_stream_stops_are_retried_until_success_before_stream_startup),
    ("simultaneous stream errors coalesce into one supervised restart", simultaneous_stream_errors_coalesce_into_one_supervised_restart),
)

DELAY_SPECS = (
    ("stream restart delay is positive capped and never zero", stream_restart_delay_is_positive_capped_and_never_zero),
)

OUTBOX_SPECS = (
    ("outbox reads accept exactly maxBytes and never truncate successful text", outbox_reads_accept_exactly_maxbytes_and_never_truncate_successful_text),
    ("oversized outbox files are quarantined unsent and later legal files still send", oversized_outbox_files_are_quarantined_unsent_and_later_legal_files_still_send),
    ("rejected outbox artifacts no longer match the txt scan or reprocess", rejected_outbox_artifacts_no_longer_match_the_txt_scan_or_reprocess),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_consent_check(name, predicate), fmt_consent, "proved") for name, predicate in CONSENT_SPECS]
        checks.extend((_stream_check(name, predicate), fmt_stream, "proved") for name, predicate in STREAM_SPECS)
        checks.extend((_delay_check(name, predicate), fmt_delay, "proved") for name, predicate in DELAY_SPECS)
        checks.extend((_outbox_check(name, predicate), fmt_outbox, "proved") for name, predicate in OUTBOX_SPECS)
        return checks

    consent_variants = (
        ("no-singleflight", "mutation starting overlapping reconciliation flights breaks single-flight", overlapping_consent_reconciliation_callers_share_one_flight),
        ("no-singleflight", "mutation overlapping reconciliation duplicates a persisted receipt send", overlapping_reconciliation_never_duplicates_a_persisted_receipt_send),
        ("expiry-failure-aborts", "mutation aborting after expiry failure skips receipt recovery", expiry_failure_is_isolated_and_receipt_resend_still_runs),
    )
    stream_variants = (
        ("start-after-stop-failure", "mutation starting after failed stop can overlap old and new streams", stream_start_waits_for_a_successful_stop_after_every_stream_error),
        ("stop-failure-not-retried", "mutation dropping a failed stop leaves the stream unrecovered", failed_stream_stops_are_retried_until_success_before_stream_startup),
        ("parallel-restart", "mutation starting parallel restarts breaks the single supervisor boundary", simultaneous_stream_errors_coalesce_into_one_supervised_restart),
    )
    delay_variants = (
        ("uncapped-delay", "mutation removing the cap makes restart delay exceed the bounded budget", stream_restart_delay_is_positive_capped_and_never_zero),
        ("zero-delay", "mutation allowing zero delay removes the positive backoff floor", stream_restart_delay_is_positive_capped_and_never_zero),
    )
    outbox_variants = (
        ("truncating-read-accepted", "mutation accepting a truncated over-limit read breaks exact byte integrity", outbox_reads_accept_exactly_maxbytes_and_never_truncate_successful_text),
        ("oversized-sent", "mutation sending an oversized outbox file crosses the XMTP byte boundary", oversized_outbox_files_are_quarantined_unsent_and_later_legal_files_still_send),
        ("reject-aborts-scan", "mutation aborting the scan after quarantine blocks later legal outbound files", oversized_outbox_files_are_quarantined_unsent_and_later_legal_files_still_send),
        ("rejected-suffix-txt", "mutation keeping .txt on a rejected artifact reprocesses quarantined output", rejected_outbox_artifacts_no_longer_match_the_txt_scan_or_reprocess),
    )

    checks = []
    for mutation, invariant, predicate in consent_variants:
        checks.append((_consent_check(invariant, predicate, mutation), fmt_consent, "counterexample"))
    for mutation, invariant, predicate in stream_variants:
        checks.append((_stream_check(invariant, predicate, mutation), fmt_stream, "counterexample"))
    for mutation, invariant, predicate in delay_variants:
        checks.append((_delay_check(invariant, predicate, mutation), fmt_delay, "counterexample"))
    for mutation, invariant, predicate in outbox_variants:
        checks.append((_outbox_check(invariant, predicate, mutation), fmt_outbox, "counterexample"))
    return checks
