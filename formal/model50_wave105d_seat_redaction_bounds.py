"""Model 50 — Wave 105D seat lifecycle serialization and credential redaction.

Grounding in Wave 105D (PR #325) on origin/main:

- ``workers/xmtp-member/src/helper/seats.ts`` serializes overlapping per-seat
  lifecycle operations through ``lifecycleTails``.  Every ``start`` first
  receives a monotonically increasing ticket.  ``stop`` synchronously
  invalidates all tickets issued so far, increments the generation, clears
  timers, and only then waits for in-flight work.  A start rechecks its
  generation both after asynchronous preparation and after ``spawn``; a stale
  child is killed rather than installed.
- ``workers/xmtp-member/src/connectors/redact.ts`` now redacts multiline PEM
  private keys, JWTs, ``github_pat``/classic GitHub tokens, Slack ``xox*`` and
  ``xapp`` tokens, AWS access key ids, and Google ``ya29`` tokens before
  connector excerpts are shown.
- ``workers/xmtp-member/src/diagnostics.ts`` redacts the same credential
  families in text, redacts environment values and sensitive object keys, and
  only then appends bounded diagnostic JSONL.

Finite scope: process operations are modeled at the atomic boundaries exposed
by the supervisor (invoke, enqueue, prepare, spawn candidate, install, stop).
JavaScript promise scheduling is represented by all finite interleavings of
those boundaries for bounded operation prefixes.  Credential bytes are symbolic
shape labels; the proof object is which shape can cross each output boundary,
not regexp engine internals.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SEAT_MODEL = "wave105d-seat-lifecycle-serialized-monotonic-ticket-boundary"
REDACTION_MODEL = "wave105d-credential-shape-redaction-boundary"

SeatMutation = Literal[
    "none",
    "tickets-reused",
    "serialization-removed",
    "stale-start-lands",
    "invalidation-delayed",
    "duplicate-start-spawns",
]
RedactionMutation = Literal[
    "none",
    "pem-jwt-missing",
    "provider-token-missing",
    "cloud-token-missing",
    "pem-order-reversed",
    "object-key-redaction-missing",
]


# ── Machine 1: overlapping seat stop/start serialization ─────────────────────


@dataclass(frozen=True)
class SeatFixture:
    initial_child: bool
    operations: tuple[str, ...]


SEAT_CASES = {
    "running-stop-restart": SeatFixture(True, ("stop", "start")),
    "inflight-stop-restart": SeatFixture(False, ("start", "stop", "start")),
    "double-start": SeatFixture(False, ("start", "start")),
    "running-start-stop": SeatFixture(True, ("start", "stop")),
}

@dataclass(frozen=True)
class SeatState:
    scenario: str
    ops_remaining: tuple[str, ...]
    queue: tuple[tuple[str, int], ...] = ()
    active_kind: str = ""  # '' / start / stop
    active_ticket: int = 0
    active_generation: int = 0
    active_phase: str = ""  # '' / prep / candidate / term-sent
    next_ticket: int = 0
    issued_tickets: tuple[int, ...] = ()
    invalidated: int = 0
    generation: int = 0
    stopping: bool = False
    live_children: int = 0
    child_generation: int = 0
    spawned_total: int = 0
    installed_total: int = 0
    killed_total: int = 0
    overlap_started: bool = False
    stale_landed: bool = False
    events: tuple[str, ...] = ()


def _seat_initial_state(scenario: str, fixture: SeatFixture) -> SeatState:
    has_child = fixture.initial_child
    return SeatState(
        scenario=scenario,
        ops_remaining=fixture.operations,
        generation=1 if has_child else 0,
        live_children=1 if has_child else 0,
        child_generation=1 if has_child else 0,
        spawned_total=1 if has_child else 0,
        installed_total=1 if has_child else 0,
    )


SEAT_INITIAL_STATES = tuple(_seat_initial_state(case, fixture) for case, fixture in SEAT_CASES.items())


def _clear_active(state: SeatState, events: tuple[str, ...]) -> SeatState:
    return replace(
        state,
        active_kind="",
        active_ticket=0,
        active_generation=0,
        active_phase="",
        events=events,
    )


def _seat_invoke_start(state: SeatState, rest: tuple[str, ...], mutation: SeatMutation) -> SeatState:
    if mutation == "tickets-reused":
        ticket = state.next_ticket or 1
        next_ticket = state.next_ticket
    else:
        ticket = state.next_ticket + 1
        next_ticket = ticket
    return replace(
        state,
        ops_remaining=rest,
        queue=state.queue + (("start", ticket),),
        next_ticket=next_ticket,
        issued_tickets=state.issued_tickets + (ticket,),
        events=state.events + (f"start-invoked-ticket-{ticket}",),
    )


def _seat_invoke_stop(state: SeatState, rest: tuple[str, ...], mutation: SeatMutation) -> SeatState:
    events = state.events + ("stop-invoked",)
    invalidated = state.invalidated
    generation = state.generation
    if mutation == "invalidation-delayed":
        events += ("mutation-stop-waits-before-invalidation",)
    else:
        invalidated = max(invalidated, state.next_ticket)
        generation += 1
        events += ("stop-invalidation-visible", "generation-incremented")
    if state.live_children:
        return replace(
            state,
            ops_remaining=rest,
            queue=state.queue + (("stop", 0),),
            invalidated=invalidated,
            generation=generation,
            stopping=True,
            events=events + ("stop-enqueued-behind-lifecycle-tail",),
        )
    return replace(
        state,
        ops_remaining=rest,
        invalidated=invalidated,
        generation=generation,
        stopping=False,
        events=events + ("stop-completed-without-child",),
    )


def _seat_begin_operation(state: SeatState, mutation: SeatMutation) -> SeatState:
    (kind, ticket), rest_queue = state.queue[0], state.queue[1:]
    base = replace(state, queue=rest_queue)
    if kind == "stop":
        generation = base.generation + 1
        if base.live_children == 0:
            return replace(
                base,
                generation=generation,
                stopping=False,
                events=base.events + ("stop-begins", "stop-completed-without-child",),
            )
        return replace(
            base,
            active_kind="stop",
            active_phase="term-sent",
            generation=generation,
            stopping=True,
            events=base.events + ("stop-begins", "SIGTERM",),
        )

    if ticket <= base.invalidated:
        return replace(
            base,
            events=base.events + (f"start-{ticket}-skipped-by-invalidated-ticket",),
        )
    if base.live_children > 0 and mutation != "duplicate-start-spawns":
        return replace(
            base,
            events=base.events + (f"start-{ticket}-noops-because-child-exists",),
        )

    generation = base.generation + 1
    action = f"start-{ticket}-begins-preparation"
    if base.live_children > 0:
        action = f"mutation-start-{ticket}-begins-despite-live-child"
    return replace(
        base,
        active_kind="start",
        active_ticket=ticket,
        active_generation=generation,
        active_phase="prep",
        generation=generation,
        stopping=False,
        events=base.events + (action,),
    )


def _seat_steps(state: SeatState, mutation: SeatMutation) -> Iterable[tuple[str, SeatState]]:
    # External calls are atomic invocation boundaries.  Only the next call in
    # the bounded prefix is offered; progress actions interleave freely with it.
    if state.ops_remaining:
        op = state.ops_remaining[0]
        rest = state.ops_remaining[1:]
        if op == "start":
            yield "invoke start and issue its monotonic ticket before enqueueing", _seat_invoke_start(state, rest, mutation)
        else:
            yield "invoke stop and make cancellation visible before waiting", _seat_invoke_stop(state, rest, mutation)

    if state.active_kind == "" and state.queue:
        yield "the per-seat lifecycle tail dequeues the next operation in FIFO order", _seat_begin_operation(state, mutation)
    elif state.active_kind != "" and state.queue and mutation == "serialization-removed" and not state.overlap_started:
        (kind, ticket), rest_queue = state.queue[0], state.queue[1:]
        yield "mutation: a queued lifecycle operation starts before the active operation completes", replace(
            state,
            queue=rest_queue,
            overlap_started=True,
            events=state.events + (f"mutation-overlap-{kind}-{ticket}",),
        )

    if state.active_kind == "start":
        if state.active_phase == "prep":
            yield "asynchronous preparation finishes and a spawn candidate is created", replace(
                state,
                active_phase="candidate",
                spawned_total=state.spawned_total + 1,
                events=state.events + (f"start-{state.active_ticket}-spawn-candidate",),
            )
            return
        if state.active_phase == "candidate":
            stale = state.active_generation != state.generation or state.stopping
            if stale and mutation != "stale-start-lands":
                yield "a stale generation candidate is killed before installation", _clear_active(
                    state,
                    state.events + (f"start-{state.active_ticket}-stale-candidate-killed",),
                )
                return
            if stale:
                yield "mutation: a stale generation candidate is installed as a live child", _clear_active(
                    replace(
                        state,
                        live_children=state.live_children + 1,
                        child_generation=state.active_generation,
                        installed_total=state.installed_total + 1,
                        stale_landed=True,
                    ),
                    state.events + (f"mutation-start-{state.active_ticket}-stale-child-installed",),
                )
                return
            yield "the current generation spawn candidate is installed as the seat child", _clear_active(
                replace(
                    state,
                    live_children=state.live_children + 1,
                    child_generation=state.active_generation,
                    installed_total=state.installed_total + 1,
                ),
                state.events + (f"start-{state.active_ticket}-child-installed",),
            )
            return

    if state.active_kind == "stop" and state.active_phase == "term-sent":
        yield "the stopped child closes and the lifecycle operation finishes before the next one", _clear_active(
            replace(
                state,
                live_children=0,
                child_generation=0,
                killed_total=state.killed_total + max(1, state.live_children),
                stopping=False,
            ),
            state.events + ("old-child-stopped", "stop-completed"),
        )


def _seat_complete(state: SeatState) -> bool:
    return not state.ops_remaining and not state.queue and not state.active_kind


def start_tickets_are_strictly_monotonic_and_stop_invalidation_is_visible_first(state: SeatState) -> bool:
    tickets = state.issued_tickets
    if any(earlier >= later for earlier, later in zip(tickets, tickets[1:])):
        return False
    if state.invalidated > state.next_ticket:
        return False
    if "stop-invoked" in state.events:
        if "stop-invalidation-visible" not in state.events:
            return False
        if state.events.index("stop-invalidation-visible") < state.events.index("stop-invoked"):
            return False
    return True


def seat_lifecycle_operations_never_overlap_per_seat(state: SeatState) -> bool:
    return not state.overlap_started


def stale_or_cancelled_start_candidates_never_land_as_live_children(state: SeatState) -> bool:
    if state.stale_landed:
        return False
    if state.live_children and not state.stopping and state.child_generation > state.generation:
        return False
    return True


def stop_restart_has_exactly_one_serialized_replacement_and_duplicate_start_never_double_spawns(state: SeatState) -> bool:
    if state.live_children > 1:
        return False
    if not _seat_complete(state):
        return True
    if state.scenario == "running-stop-restart":
        if not (state.spawned_total == 2 and state.installed_total == 2 and state.killed_total == 1 and state.live_children == 1):
            return False
        if "old-child-stopped" not in state.events or not any(event.endswith("child-installed") for event in state.events):
            return False
        install_index = next(index for index, event in enumerate(state.events) if event.endswith("child-installed"))
        return state.events.index("old-child-stopped") < install_index
    if state.scenario == "double-start":
        return state.spawned_total == 1 and state.installed_total == 1 and state.live_children == 1
    return True


def fmt_seat(state: SeatState) -> str:
    return (
        f"seat[{state.scenario}, active={state.active_kind or '-'}:{state.active_phase or '-'}, "
        f"queue={len(state.queue)}, tickets={state.issued_tickets}, invalidated={state.invalidated}, "
        f"gen={state.generation}, live={state.live_children}, childgen={state.child_generation}]"
    )


# ── Machine 2: PEM/JWT/cloud-provider credential redaction ───────────────────

SHAPE_FRAGMENTS = {
    "pem": ("pem-begin", "pem-body", "pem-end"),
    "jwt": ("jwt-header", "jwt-payload", "jwt-signature"),
    "github": ("github-pat-token",),
    "slack": ("slack-xox-token",),
    "aws": ("aws-access-key",),
    "google": ("google-ya29-token",),
    "combined": (
        "pem-begin",
        "pem-body",
        "pem-end",
        "jwt-header",
        "jwt-payload",
        "jwt-signature",
        "github-pat-token",
        "slack-xox-token",
        "aws-access-key",
        "google-ya29-token",
    ),
    "clean": (),
    "object": ("object-secret-value",),
}

SECRET_SHAPES = ("pem", "jwt", "github", "slack", "aws", "google", "combined")


@dataclass(frozen=True)
class RedactionFixture:
    surface: str  # connector / diagnostics-text / diagnostics-object
    shape: str


REDACTION_CASES = {
    f"{surface}-{shape}": RedactionFixture(surface, shape)
    for surface in ("connector", "diagnostics-text")
    for shape in ("pem", "jwt", "github", "slack", "aws", "google", "combined", "clean")
}
REDACTION_CASES.update(
    {
        "diagnostics-object-sensitive": RedactionFixture("diagnostics-object", "object"),
        "diagnostics-object-clean": RedactionFixture("diagnostics-object", "clean"),
    }
)


@dataclass(frozen=True)
class RedactionState:
    scenario: str
    stage: str = "input"  # input / redacted / written / terminal
    events: tuple[str, ...] = ()
    unredacted: frozenset[str] = frozenset()
    pem_atomic_event: bool = False
    sensitive_key_raw: bool = False
    depth_bounded: bool = True
    length_bounded: bool = True
    nonsecret_preserved: bool = True
    jsonl_written: bool = False
    terminal: bool = False


REDACTION_INITIAL = tuple(RedactionState(case) for case in REDACTION_CASES)


def _mutation_leaks(shape: str, mutation: RedactionMutation) -> frozenset[str]:
    fragments = set(SHAPE_FRAGMENTS[shape])
    leaked: set[str] = set()
    if mutation == "pem-jwt-missing":
        leaked.update(fragment for fragment in fragments if fragment.startswith(("pem-", "jwt-")))
    if mutation == "provider-token-missing":
        leaked.update(fragment for fragment in fragments if fragment.startswith(("github-", "slack-")))
    if mutation == "cloud-token-missing":
        leaked.update(fragment for fragment in fragments if fragment.startswith(("aws-", "google-")))
    if mutation == "pem-order-reversed":
        leaked.update(fragment for fragment in fragments if fragment.startswith("pem-"))
    return frozenset(leaked)


def _redaction_finish(state: RedactionState, **updates) -> RedactionState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _redaction_steps(state: RedactionState, mutation: RedactionMutation) -> Iterable[tuple[str, RedactionState]]:
    if state.terminal:
        return
    fixture = REDACTION_CASES[state.scenario]

    if state.stage == "input":
        leaks = _mutation_leaks(fixture.shape, mutation)
        pem_atomic = mutation != "pem-order-reversed"
        events = state.events + (("pem-atomic-before-token-patterns",) if pem_atomic else ("mutation-narrow-patterns-before-pem",))
        if fixture.surface == "connector":
            action = "redactSecrets consumes PEM JWT provider and cloud credential shapes before excerpting"
            yield action, _redaction_finish(
                state,
                events=events + ("connector-redaction-complete",),
                unredacted=leaks,
                pem_atomic_event=pem_atomic,
            )
            return
        if fixture.surface == "diagnostics-text":
            action = "redactSensitiveText consumes PEM JWT provider and cloud credential shapes before diagnostics output"
            yield action, _redaction_finish(
                state,
                events=events + ("diagnostics-text-redaction-complete",),
                unredacted=leaks,
                pem_atomic_event=pem_atomic,
            )
            return

        sensitive_raw = mutation == "object-key-redaction-missing"
        action = "redactValue redacts sensitive object keys recursively before appendDiagnosticEvent writes JSONL"
        if sensitive_raw:
            action = "mutation: sensitive object keys are serialized without redaction"
        yield action, replace(
            state,
            stage="written",
            events=events + ("redactValue-before-appendJsonLineBounded",),
            unredacted=frozenset() if fixture.shape == "clean" else frozenset(("object-secret-value",) if sensitive_raw else ()),
            sensitive_key_raw=sensitive_raw,
            depth_bounded=True,
            length_bounded=True,
            nonsecret_preserved=True,
        )
        return

    if state.stage == "written":
        yield "the bounded diagnostic JSONL append receives only the redacted projection", _redaction_finish(
            state,
            events=state.events + ("appendJsonLineBounded",),
            jsonl_written=True,
        )


def connector_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes(state: RedactionState) -> bool:
    if not state.terminal or REDACTION_CASES[state.scenario].surface != "connector":
        return True
    if REDACTION_CASES[state.scenario].shape not in SECRET_SHAPES:
        return True
    return not state.unredacted


def diagnostics_text_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes(state: RedactionState) -> bool:
    if not state.terminal or REDACTION_CASES[state.scenario].surface != "diagnostics-text":
        return True
    if REDACTION_CASES[state.scenario].shape not in SECRET_SHAPES:
        return True
    return not state.unredacted


def pem_private_keys_are_redacted_as_one_multiline_unit_before_narrower_token_patterns(state: RedactionState) -> bool:
    if not state.terminal or REDACTION_CASES[state.scenario].shape not in {"pem", "combined"}:
        return True
    return (
        state.pem_atomic_event
        and "pem-atomic-before-token-patterns" in state.events
        and not any(fragment.startswith("pem-") for fragment in state.unredacted)
    )


def diagnostic_objects_redact_sensitive_keys_before_bounded_jsonl_and_preserve_nonsecret_shape(state: RedactionState) -> bool:
    if REDACTION_CASES[state.scenario].surface != "diagnostics-object":
        return True
    if not state.terminal:
        if not state.jsonl_written:
            return "appendJsonLineBounded" not in state.events
        return not state.sensitive_key_raw
    return (
        state.jsonl_written
        and not state.sensitive_key_raw
        and not state.unredacted
        and state.depth_bounded
        and state.length_bounded
        and state.nonsecret_preserved
        and state.events.index("redactValue-before-appendJsonLineBounded") < state.events.index("appendJsonLineBounded")
    )


def fmt_redaction(state: RedactionState) -> str:
    fixture = REDACTION_CASES[state.scenario]
    leaks = ",".join(sorted(state.unredacted)) or "-"
    return (
        f"redact[{fixture.surface}/{fixture.shape}, leaks={leaks}, keyraw={state.sensitive_key_raw}, "
        f"jsonl={state.jsonl_written}]"
    )


# ── Harness ──────────────────────────────────────────────────────────────────


def _seat_check(invariant: str, predicate, mutation: SeatMutation = "none"):
    return bfs_check(
        model=SEAT_MODEL if mutation == "none" else f"{SEAT_MODEL}/{mutation}",
        invariant=invariant,
        initial=SEAT_INITIAL_STATES,
        successors=lambda state: _seat_steps(state, mutation),
        holds=predicate,
    )


def _redaction_check(invariant: str, predicate, mutation: RedactionMutation = "none"):
    return bfs_check(
        model=REDACTION_MODEL if mutation == "none" else f"{REDACTION_MODEL}/{mutation}",
        invariant=invariant,
        initial=REDACTION_INITIAL,
        successors=lambda state: _redaction_steps(state, mutation),
        holds=predicate,
    )


SEAT_SPECS = (
    ("start tickets are strictly monotonic and stop invalidation is visible first", start_tickets_are_strictly_monotonic_and_stop_invalidation_is_visible_first),
    ("seat lifecycle operations never overlap per seat", seat_lifecycle_operations_never_overlap_per_seat),
    ("stale or cancelled start candidates never land as live children", stale_or_cancelled_start_candidates_never_land_as_live_children),
    ("stop restart has exactly one serialized replacement and duplicate start never double spawns", stop_restart_has_exactly_one_serialized_replacement_and_duplicate_start_never_double_spawns),
)

REDACTION_SPECS = (
    ("connector never outputs pem jwt github slack aws or google credential shapes", connector_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes),
    ("diagnostics text never outputs pem jwt github slack aws or google credential shapes", diagnostics_text_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes),
    ("pem private keys are redacted as one multiline unit before narrower token patterns", pem_private_keys_are_redacted_as_one_multiline_unit_before_narrower_token_patterns),
    ("diagnostic objects redact sensitive keys before bounded jsonl and preserve nonsecret shape", diagnostic_objects_redact_sensitive_keys_before_bounded_jsonl_and_preserve_nonsecret_shape),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_seat_check(name, predicate), fmt_seat, "proved") for name, predicate in SEAT_SPECS]
        checks.extend((_redaction_check(name, predicate), fmt_redaction, "proved") for name, predicate in REDACTION_SPECS)
        return checks

    seat_variants = (
        ("tickets-reused", "mutation reusing start tickets violates monotonic ticket identity", start_tickets_are_strictly_monotonic_and_stop_invalidation_is_visible_first),
        ("serialization-removed", "mutation removing lifecycle serialization overlaps stop and start", seat_lifecycle_operations_never_overlap_per_seat),
        ("stale-start-lands", "mutation installing a stale generation violates cancellation fencing", stale_or_cancelled_start_candidates_never_land_as_live_children),
        ("invalidation-delayed", "mutation delaying stop invalidation violates cancellation visibility ordering", start_tickets_are_strictly_monotonic_and_stop_invalidation_is_visible_first),
        ("duplicate-start-spawns", "mutation starting over a live child double-spawns the seat", stop_restart_has_exactly_one_serialized_replacement_and_duplicate_start_never_double_spawns),
    )
    redaction_variants = (
        ("pem-jwt-missing", "mutation omitting PEM and JWT redaction leaks private key and bearer credential shapes", connector_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes),
        ("provider-token-missing", "mutation omitting GitHub and Slack redaction leaks provider tokens", diagnostics_text_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes),
        ("cloud-token-missing", "mutation omitting AWS and Google redaction leaks cloud credentials", diagnostics_text_never_outputs_pem_jwt_github_slack_aws_or_google_credential_shapes),
        ("pem-order-reversed", "mutation applying narrow token patterns before the multiline PEM pattern leaves key fragments", pem_private_keys_are_redacted_as_one_multiline_unit_before_narrower_token_patterns),
        ("object-key-redaction-missing", "mutation serializing sensitive object keys leaks diagnostic secrets", diagnostic_objects_redact_sensitive_keys_before_bounded_jsonl_and_preserve_nonsecret_shape),
    )

    checks = []
    for mutation, invariant, predicate in seat_variants:
        checks.append((_seat_check(invariant, predicate, mutation), fmt_seat, "counterexample"))
    for mutation, invariant, predicate in redaction_variants:
        checks.append((_redaction_check(invariant, predicate, mutation), fmt_redaction, "counterexample"))
    return checks
