"""Model 48 — Wave 103D shared task-round protocol boundaries.

Grounding (real source at origin/main ff98611):

- ``workers/xmtp-member/src/canonical.ts`` is the single owner of
  ``MAX_TASK_ROUNDS = 64``.
- ``workers/xmtp-member/src/envelope.ts`` imports that constant and applies the
  same integer 1..64 round boundary to task, result, and verdict envelopes.
  Invalid rounds reject the whole envelope; they are never clamped or partially
  decoded.  Verdicts additionally require an empty challenge exactly when
  accepted and a bounded non-empty challenge when rejected.
- ``workers/xmtp-member/src/rulesEngine.ts`` imports the same constant and
  admits Hub ``default_max_rounds`` only when it is an integer in 1..64.
- ``workers/xmtp-member/src/coordinator.ts`` imports the same constant.  Its
  ``nextStep`` treats accepted verdicts as done, otherwise retries only below
  a cap clamped to 64, with invalid injected caps falling back to the factory
  default three.

Finite scope: envelope fields unrelated to round/challenge shape are fixed to
valid representatives.  Round values cover negative, zero, legacy-boundary,
64/65, large, float, string, and boolean shapes.  Coordinator inputs cover both
the normalized Hub path and direct callers because ``nextStep`` is exported.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

ENVELOPE_MODEL = "member-envelope-shared-round-boundary"
PIPELINE_MODEL = "member-hub-coordinator-round-cap-pipeline"

EnvelopeMutation = Literal["none", "legacy-cap-3", "cap-removed", "clamp-round"]
PipelineMutation = Literal["none", "hub-cap-removed", "coordinator-unbounded", "invalid-cap-used"]


# ── Machine 1: task/result/verdict envelope round boundary ──


ROUND_INPUTS = (
    (-1, "int"),
    (0, "int"),
    (1, "int"),
    (3, "int"),
    (4, "int"),
    (64, "int"),
    (65, "int"),
    (100, "int"),
    (1, "float"),
    (1, "string"),
    (1, "bool"),
)
VERDICT_SHAPES = ("not-verdict", "valid-accept", "valid-reject", "accept-nonempty", "reject-empty", "reject-long")


@dataclass(frozen=True)
class EnvelopeState:
    kind: str  # task / result / verdict
    round_value: int
    round_type: str
    verdict_shape: str
    stage: str = "decode"  # decode / terminal
    terminal: bool = False
    decoded: bool = False
    rejected: bool = False
    round_accepted: bool = False
    output_round: int = 0
    clamped: bool = False
    shape_accepted: bool = False


def _envelope_initial() -> tuple[EnvelopeState, ...]:
    states = []
    seen = set()
    for kind, (round_value, round_type), shape in product(("task", "result", "verdict"), ROUND_INPUTS, VERDICT_SHAPES):
        if kind != "verdict" and shape != "not-verdict":
            continue
        if kind == "verdict" and shape == "not-verdict":
            continue
        key = (kind, round_value, round_type, shape)
        if key in seen:
            continue
        seen.add(key)
        states.append(EnvelopeState(kind, round_value, round_type, shape))
    return tuple(states)


ENVELOPE_INITIAL = _envelope_initial()


def _valid_verdict_shape(shape: str) -> bool:
    return shape in {"valid-accept", "valid-reject"}


def _envelope_steps(state: EnvelopeState, mutation: EnvelopeMutation) -> Iterable[tuple[str, EnvelopeState]]:
    if state.terminal:
        return

    integer = state.round_type == "int"
    positive = integer and state.round_value >= 1
    if mutation == "legacy-cap-3":
        round_ok = positive and state.round_value <= 3
        output_round = state.round_value
        clamped = False
    elif mutation == "cap-removed":
        round_ok = positive
        output_round = state.round_value
        clamped = False
    elif mutation == "clamp-round":
        round_ok = positive
        output_round = min(state.round_value, 64) if positive else state.round_value
        clamped = positive and state.round_value > 64
    else:
        round_ok = positive and state.round_value <= 64
        output_round = state.round_value
        clamped = False

    shape_ok = state.kind != "verdict" or _valid_verdict_shape(state.verdict_shape)
    decoded = round_ok and shape_ok
    action = "the shared MAX_TASK_ROUNDS integer boundary accepts exactly rounds 1..64 with valid kind-specific shape"
    if mutation == "legacy-cap-3":
        action = "mutation: the legacy three-round cap rejects protocol-valid rounds"
    elif mutation == "cap-removed":
        action = "mutation: the round upper bound is removed"
    elif mutation == "clamp-round":
        action = "mutation: an out-of-range round is clamped instead of rejected"
    yield action, replace(
        state,
        stage="terminal",
        terminal=True,
        decoded=decoded,
        rejected=not decoded,
        round_accepted=round_ok,
        output_round=output_round,
        clamped=clamped,
        shape_accepted=shape_ok,
    )


def task_result_and_verdict_rounds_accept_exactly_integers_one_through_64(state: EnvelopeState) -> bool:
    if not state.terminal or not state.shape_accepted:
        return True
    expected = state.round_type == "int" and 1 <= state.round_value <= 64
    return state.round_accepted == expected and state.decoded == expected


def invalid_rounds_reject_the_whole_envelope_without_clamping_or_partial_decode(state: EnvelopeState) -> bool:
    if not state.terminal:
        return True
    valid_round = state.round_type == "int" and 1 <= state.round_value <= 64
    if not valid_round:
        return not state.decoded or (state.clamped is False and state.output_round == state.round_value)
    if state.decoded:
        return not state.clamped and state.output_round == state.round_value
    return True


def verdict_challenge_shape_is_exact_at_the_decode_boundary(state: EnvelopeState) -> bool:
    if state.kind != "verdict" or not state.terminal:
        return True
    valid_round = state.round_type == "int" and 1 <= state.round_value <= 64
    if not valid_round:
        return True
    return state.decoded == _valid_verdict_shape(state.verdict_shape)


def fmt_envelope(state: EnvelopeState) -> str:
    return (
        f"envelope[{state.kind}, round={state.round_value}/{state.round_type}, shape={state.verdict_shape}, "
        f"decoded={state.decoded}, out={state.output_round}, clamped={state.clamped}]"
    )


# ── Machine 2: Hub normalization to coordinator round-cap pipeline ──


HUB_INPUTS = (
    (None, "absent"),
    (0, "int"),
    (1, "int"),
    (3, "int"),
    (64, "int"),
    (65, "int"),
    (100, "int"),
    (-1, "int"),
    (1, "float"),
    (3, "string"),
)


@dataclass(frozen=True)
class PipelineState:
    source: str  # normalized / direct
    hub_value: int | None
    hub_type: str
    task_round: int
    verdict_accepted: bool
    stage: str = "normalize"  # normalize / coordinate / terminal
    terminal: bool = False
    settings_value: int | None = None
    settings_present: bool = False
    invalid_settings_admitted: bool = False
    cap: int = 0
    outcome: str = ""
    next_round: int = 0


PIPELINE_INITIAL = tuple(
    PipelineState(source, value, value_type, task_round, accepted)
    for source, (value, value_type), task_round, accepted in product(
        ("normalized", "direct"), HUB_INPUTS, (1, 3, 63, 64), (True, False)
    )
)


def _pipeline_terminal(state: PipelineState, **updates) -> PipelineState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _valid_hub_round(value: int | None, value_type: str) -> bool:
    return value_type == "int" and value is not None and 1 <= value <= 64


def _pipeline_steps(state: PipelineState, mutation: PipelineMutation) -> Iterable[tuple[str, PipelineState]]:
    if state.terminal:
        return

    if state.stage == "normalize":
        if state.source == "direct":
            yield "a direct caller injects maxRounds into nextStep without Hub normalization", replace(
                state,
                stage="coordinate",
                settings_value=state.hub_value,
                settings_present=state.hub_value is not None,
            )
            return
        valid = _valid_hub_round(state.hub_value, state.hub_type)
        admitted = valid or (mutation == "hub-cap-removed" and state.hub_type == "int" and state.hub_value is not None and state.hub_value >= 1)
        settings = state.hub_value if admitted else None
        action = "Hub default_max_rounds normalization admits exactly integers 1..64 and omits every invalid value"
        if mutation == "hub-cap-removed":
            action = "mutation: Hub default_max_rounds normalization removes the upper bound"
        yield action, replace(
            state,
            stage="coordinate",
            settings_value=settings,
            settings_present=admitted,
            invalid_settings_admitted=admitted and not valid,
        )
        return

    if state.stage == "coordinate":
        value = state.settings_value if state.settings_present else None
        integer_positive = isinstance(value, int) and not isinstance(value, bool) and value is not None and value >= 1
        if value is None:
            cap = 3
        elif integer_positive:
            cap = value if mutation == "coordinator-unbounded" else min(value, 64)
        else:
            cap = value if mutation == "invalid-cap-used" and isinstance(value, int) else 3
        if state.verdict_accepted:
            outcome = "done"
            next_round = state.task_round
        else:
            outcome = "retry" if state.task_round < cap else "escalate"
            next_round = state.task_round + 1 if outcome == "retry" else state.task_round
        action = "nextStep accepts done immediately or retries only while the round is below the shared clamped cap"
        if mutation == "coordinator-unbounded":
            action = "mutation: nextStep uses an unbounded maxRounds cap"
        elif mutation == "invalid-cap-used":
            action = "mutation: nextStep uses an invalid numeric cap instead of the fallback three"
        yield action, _pipeline_terminal(
            state,
            cap=cap,
            outcome=outcome,
            next_round=next_round,
        )


def hub_default_max_rounds_normalization_admits_exactly_integers_one_through_64(state: PipelineState) -> bool:
    if state.source != "normalized" or not state.terminal:
        return True
    expected = _valid_hub_round(state.hub_value, state.hub_type)
    if state.settings_present != expected:
        return False
    return not state.invalid_settings_admitted and (not expected or state.settings_value == state.hub_value)


def coordinator_caps_stay_inside_one_through_64_and_invalid_input_falls_back_to_three(state: PipelineState) -> bool:
    if not state.terminal:
        return True
    if not 1 <= state.cap <= 64:
        return False
    value = state.settings_value if state.settings_present else None
    integer_positive = isinstance(value, int) and not isinstance(value, bool) and value is not None and value >= 1
    invalid_supplied = state.settings_present and not integer_positive
    return not invalid_supplied or state.cap == 3


def accepted_verdicts_are_done_independent_of_round_or_cap(state: PipelineState) -> bool:
    if not state.terminal or not state.verdict_accepted:
        return True
    return state.outcome == "done" and state.next_round == state.task_round


def rejected_verdicts_retry_only_below_cap_and_never_emit_round_65(state: PipelineState) -> bool:
    if not state.terminal or state.verdict_accepted:
        return True
    expected = "retry" if state.task_round < state.cap else "escalate"
    if state.outcome != expected:
        return False
    if state.outcome == "retry":
        return state.next_round == state.task_round + 1 and state.next_round <= 64
    return state.next_round == state.task_round


def fmt_pipeline(state: PipelineState) -> str:
    return (
        f"pipeline[{state.source}, hub={state.hub_value}/{state.hub_type}, settings={state.settings_value}, "
        f"round={state.task_round}, cap={state.cap}, outcome={state.outcome}->{state.next_round}]"
    )


# ── Harness ──


def _envelope_check(invariant: str, predicate, mutation: EnvelopeMutation = "none"):
    return bfs_check(
        model=ENVELOPE_MODEL if mutation == "none" else f"{ENVELOPE_MODEL}/{mutation}",
        invariant=invariant,
        initial=ENVELOPE_INITIAL,
        successors=lambda state: _envelope_steps(state, mutation),
        holds=predicate,
    )


def _pipeline_check(invariant: str, predicate, mutation: PipelineMutation = "none"):
    return bfs_check(
        model=PIPELINE_MODEL if mutation == "none" else f"{PIPELINE_MODEL}/{mutation}",
        invariant=invariant,
        initial=PIPELINE_INITIAL,
        successors=lambda state: _pipeline_steps(state, mutation),
        holds=predicate,
    )


ENVELOPE_SPECS = (
    ("task result and verdict rounds accept exactly integers one through 64", task_result_and_verdict_rounds_accept_exactly_integers_one_through_64),
    ("invalid rounds reject the whole envelope without clamping or partial decode", invalid_rounds_reject_the_whole_envelope_without_clamping_or_partial_decode),
    ("verdict challenge shape is exact at the decode boundary", verdict_challenge_shape_is_exact_at_the_decode_boundary),
)

PIPELINE_SPECS = (
    ("Hub defaultMaxRounds normalization admits exactly integers one through 64", hub_default_max_rounds_normalization_admits_exactly_integers_one_through_64),
    ("coordinator caps stay inside one through 64 and invalid input falls back to three", coordinator_caps_stay_inside_one_through_64_and_invalid_input_falls_back_to_three),
    ("accepted verdicts are done independent of round or cap", accepted_verdicts_are_done_independent_of_round_or_cap),
    ("rejected verdicts retry only below cap and never emit round 65", rejected_verdicts_retry_only_below_cap_and_never_emit_round_65),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_envelope_check(name, predicate), fmt_envelope, "proved") for name, predicate in ENVELOPE_SPECS]
        checks.extend((_pipeline_check(name, predicate), fmt_pipeline, "proved") for name, predicate in PIPELINE_SPECS)
        return checks

    envelope_variants = (
        ("legacy-cap-3", "mutation restoring the legacy three-round cap rejects protocol-valid rounds", task_result_and_verdict_rounds_accept_exactly_integers_one_through_64),
        ("cap-removed", "mutation removing the shared upper round bound accepts round 65", task_result_and_verdict_rounds_accept_exactly_integers_one_through_64),
        ("clamp-round", "mutation clamping round 65 creates a partial decode instead of fail-closed rejection", invalid_rounds_reject_the_whole_envelope_without_clamping_or_partial_decode),
    )
    pipeline_variants = (
        ("hub-cap-removed", "mutation admitting Hub round 65 breaks normalization fail-closed boundaries", hub_default_max_rounds_normalization_admits_exactly_integers_one_through_64),
        ("coordinator-unbounded", "mutation removing the coordinator clamp can emit beyond round 64", rejected_verdicts_retry_only_below_cap_and_never_emit_round_65),
        ("invalid-cap-used", "mutation using an invalid cap violates the bounded fallback contract", coordinator_caps_stay_inside_one_through_64_and_invalid_input_falls_back_to_three),
    )

    checks = []
    for mutation, invariant, predicate in envelope_variants:
        checks.append((_envelope_check(invariant, predicate, mutation), fmt_envelope, "counterexample"))
    for mutation, invariant, predicate in pipeline_variants:
        checks.append((_pipeline_check(invariant, predicate, mutation), fmt_pipeline, "counterexample"))
    return checks
