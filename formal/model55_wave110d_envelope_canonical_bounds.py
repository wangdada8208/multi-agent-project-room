"""Model 55 — Wave 110D canonical JSON and envelope boundary proofs.

Grounding in Wave 110D (PR #341) on origin/main:

- ``workers/xmtp-member/src/canonical.ts`` serializes objects directly from
  sorted ``Object.keys`` with ``Reflect.get`` and explicit key quoting.  This
  preserves numeric-like key order as strings and own ``__proto__`` keys, while
  arrays turn unsupported positions into ``null`` and object fields with
  unsupported values are omitted.
- ``paramsShapeOk`` enforces depth, shared key-count, and array-length budgets;
  ``jsonUtf8Bytes`` measures serialized UTF-8 bytes and fails closed for cyclic
  or unserializable values.
- ``workers/xmtp-member/src/envelope.ts`` and ``outgoingRequest.ts`` require
  real ordered UTC calendar dates, reject control characters in identifiers and
  text purposes with the exact text-control allowance for tab/LF/CR, measure the
  whole envelope in UTF-8 bytes, and reject bad purposes in outbound builders.

Finite scope: inputs are represented by boundary classes rather than every
Unicode string.  Byte and UTF-16 lengths are explicit fixture values chosen
around the production caps.  Hashing and network transport are outside the
model; canonical strings and validation decisions are the modeled behavior.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MODEL = "wave110d-canonical-json-envelope-date-control-byte-boundary"

Mutation = Literal[
    "none",
    "legacy-object-order",
    "array-undefined-dropped",
    "shape-caps-removed",
    "utf16-param-cap",
    "regex-only-date",
    "control-chars-accepted",
    "utf16-envelope-cap",
]

MAX_DEPTH = 8
MAX_KEYS = 128
MAX_ARRAY = 200
MAX_PARAM_BYTES = 8192
MAX_ENVELOPE_BYTES = 64 * 1024

# case -> (family, valid in the real boundary, utf16 length, utf8 byte length)
CASES = {
    "canon-numeric-keys": ("canonical", True, 0, 0),
    "canon-proto-key": ("canonical", True, 0, 0),
    "canon-array-undefined": ("canonical-array", True, 0, 0),
    "canon-object-undefined": ("canonical-array", True, 0, 0),
    "canon-root-undefined": ("canonical-array", False, 0, 0),
    "shape-depth-8": ("shape", True, 0, 0),
    "shape-depth-9": ("shape", False, 0, 0),
    "shape-keys-128": ("shape", True, 0, 0),
    "shape-keys-129": ("shape", False, 0, 0),
    "shape-array-200": ("shape", True, 0, 0),
    "shape-array-201": ("shape", False, 0, 0),
    "params-small": ("params-bytes", True, 32, 32),
    "params-multibyte-overbytes": ("params-bytes", False, 2732, 8198),
    "params-cyclic": ("params-cyclic", False, 0, 0),
    "date-valid-order": ("date", True, 0, 0),
    "date-valid-leap-day": ("date", True, 0, 0),
    "date-invalid-feb29": ("date", False, 0, 0),
    "date-invalid-apr31": ("date", False, 0, 0),
    "date-reversed": ("date", False, 0, 0),
    "request-id-valid": ("control", True, 0, 0),
    "request-id-nul": ("control", False, 0, 0),
    "request-id-lf": ("control", False, 0, 0),
    "request-id-del": ("control", False, 0, 0),
    "purpose-nul": ("control", False, 0, 0),
    "purpose-vtab": ("control", False, 0, 0),
    "purpose-internal-tab": ("control", True, 0, 0),
    "purpose-internal-newline": ("control", True, 0, 0),
    "wire-small": ("wire-bytes", True, 128, 128),
    "wire-multibyte-overbytes": ("wire-bytes", False, 60_000, 70_000),
}


@dataclass(frozen=True)
class EnvelopeState:
    case: str
    terminal: bool = False
    accepted: bool = False
    output: str = ""
    error: str = ""
    events: tuple[str, ...] = ()


INITIAL = tuple(EnvelopeState(case) for case in CASES)


def _finish(state: EnvelopeState, *, accepted: bool = False, output: str = "", error: str = "", event: str) -> EnvelopeState:
    return replace(state, terminal=True, accepted=accepted, output=output, error=error, events=(event,))


def _canonical(case: str, mutation: Mutation) -> tuple[bool, str, str, str]:
    if mutation == "legacy-object-order":
        if case == "canon-numeric-keys":
            return True, '{"2":2,"10":1}', "", "mutation-legacy-numeric-order"
        if case == "canon-proto-key":
            return True, '{"a":1}', "", "mutation-proto-key-dropped"
    if case == "canon-numeric-keys":
        return True, '{"10":1,"2":2}', "", "sorted-string-keys-exact"
    if case == "canon-proto-key":
        return True, '{"__proto__":{"x":2},"a":1}', "", "own-proto-key-preserved"
    return True, "", "", "canonical-object-unrelated"


def _canonical_array(case: str, mutation: Mutation) -> tuple[bool, str, str, str]:
    if mutation == "array-undefined-dropped":
        if case == "canon-array-undefined":
            return True, "[1]", "", "mutation-array-undefined-dropped"
        if case == "canon-object-undefined":
            return True, "{}", "", "mutation-object-undefined-dropped-too-far"
        if case == "canon-root-undefined":
            return True, "null", "", "mutation-unsupported-root-serialized"
    if case == "canon-array-undefined":
        return True, "[null,1]", "", "array-undefined-becomes-null"
    if case == "canon-object-undefined":
        return True, '{"a":1}', "", "object-undefined-field-omitted"
    return False, "", "canonical_json_unsupported", "unsupported-root-rejected"


def envelope_steps(state: EnvelopeState, mutation: Mutation) -> Iterable[tuple[str, EnvelopeState]]:
    if state.terminal:
        return
    family, valid, utf16_len, byte_len = CASES[state.case]

    if family == "canonical":
        accepted, output, error, event = _canonical(state.case, mutation)
        yield "serialize canonical JSON with sorted own keys and no object reconstruction", _finish(
            state,
            accepted=accepted,
            output=output,
            error=error,
            event=event,
        )
        return

    if family == "canonical-array":
        accepted, output, error, event = _canonical_array(state.case, mutation)
        yield "serialize arrays objects and unsupported roots with exact canonical JSON semantics", _finish(
            state,
            accepted=accepted,
            output=output,
            error=error,
            event=event,
        )
        return

    if family == "shape":
        accepted = valid or mutation == "shape-caps-removed"
        yield "enforce depth shared-key and array-length budgets before hashing or persistence", _finish(
            state,
            accepted=accepted,
            error="" if accepted else "bad_params",
            event="mutation-shape-caps-removed" if accepted and not valid else ("shape-accepted" if accepted else "shape-rejected"),
        )
        return

    if family == "params-bytes":
        if mutation == "utf16-param-cap":
            accepted = utf16_len <= MAX_PARAM_BYTES
            event = "mutation-utf16-param-cap"
        else:
            accepted = byte_len <= MAX_PARAM_BYTES
            event = "utf8-param-byte-cap"
        yield "measure action params in serialized UTF-8 bytes before approval binding", _finish(
            state,
            accepted=accepted,
            error="" if accepted else "bad_params",
            event=event,
        )
        return

    if family == "params-cyclic":
        accepted = False
        yield "fail closed when params cannot be serialized for byte measurement", _finish(
            state,
            accepted=accepted,
            error="bad_params",
            event="cyclic-params-fail-closed",
        )
        return

    if family == "date":
        accepted = valid or mutation == "regex-only-date"
        yield "require real ordered UTC calendar dates in outbound and decoded envelopes", _finish(
            state,
            accepted=accepted,
            error="" if accepted else "bad_range",
            event="mutation-regex-only-date" if accepted and not valid else ("date-accepted" if accepted else "date-rejected"),
        )
        return

    if family == "control":
        accepted = valid or mutation == "control-chars-accepted"
        yield "apply exact identifier and bounded-text control-character rules at the envelope boundary", _finish(
            state,
            accepted=accepted,
            error="" if accepted else "bad_control_or_identifier",
            event="mutation-control-chars-accepted" if accepted and not valid else ("control-accepted" if accepted else "control-rejected"),
        )
        return

    if mutation == "utf16-envelope-cap":
        accepted = utf16_len <= MAX_ENVELOPE_BYTES
        event = "mutation-utf16-envelope-cap"
    else:
        accepted = byte_len <= MAX_ENVELOPE_BYTES
        event = "utf8-envelope-byte-cap"
    yield "measure the whole wire envelope in UTF-8 bytes before JSON parsing", _finish(
        state,
        accepted=accepted,
        error="" if accepted else "envelope_too_large",
        event=event,
    )


def canonical_numeric_like_keys_and_own_proto_keys_are_exact(state: EnvelopeState) -> bool:
    if not state.terminal:
        return True
    if state.case == "canon-numeric-keys":
        return state.accepted and state.output == '{"10":1,"2":2}'
    if state.case == "canon-proto-key":
        return state.accepted and state.output == '{"__proto__":{"x":2},"a":1}'
    return True


def canonical_arrays_undefined_fields_and_unsupported_roots_are_exact(state: EnvelopeState) -> bool:
    if not state.terminal:
        return True
    if state.case == "canon-array-undefined":
        return state.accepted and state.output == "[null,1]"
    if state.case == "canon-object-undefined":
        return state.accepted and state.output == '{"a":1}'
    if state.case == "canon-root-undefined":
        return not state.accepted and state.error == "canonical_json_unsupported"
    return True


def parameter_shape_depth_shared_keys_and_arrays_are_bounded(state: EnvelopeState) -> bool:
    if not state.terminal or CASES[state.case][0] != "shape":
        return True
    return state.accepted == CASES[state.case][1] and (state.accepted or state.error == "bad_params")


def action_param_caps_use_utf8_bytes_and_unserializable_params_fail_closed(state: EnvelopeState) -> bool:
    if not state.terminal:
        return True
    if state.case == "params-small":
        return state.accepted
    if state.case in {"params-multibyte-overbytes", "params-cyclic"}:
        return not state.accepted and state.error == "bad_params"
    return True


def envelope_date_ranges_are_real_ordered_calendar_dates(state: EnvelopeState) -> bool:
    if not state.terminal or CASES[state.case][0] != "date":
        return True
    return state.accepted == CASES[state.case][1] and (state.accepted or state.error == "bad_range")


def identifiers_and_purposes_enforce_exact_control_character_boundaries(state: EnvelopeState) -> bool:
    if not state.terminal or CASES[state.case][0] != "control":
        return True
    return state.accepted == CASES[state.case][1] and (state.accepted or state.error == "bad_control_or_identifier")


def whole_envelope_caps_use_utf8_bytes_not_utf16_length(state: EnvelopeState) -> bool:
    if not state.terminal or CASES[state.case][0] != "wire-bytes":
        return True
    return state.accepted == CASES[state.case][1] and (state.accepted or state.error == "envelope_too_large")


def fmt_envelope(state: EnvelopeState) -> str:
    return f"envelope[{state.case}, accepted={state.accepted}, out={state.output or '-'}, err={state.error or '-'}]"


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=invariant,
        initial=INITIAL,
        successors=lambda state: envelope_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("canonical numeric-like keys and own proto keys are exact", canonical_numeric_like_keys_and_own_proto_keys_are_exact),
    ("canonical arrays undefined fields and unsupported roots are exact", canonical_arrays_undefined_fields_and_unsupported_roots_are_exact),
    ("parameter shape depth shared keys and arrays are bounded", parameter_shape_depth_shared_keys_and_arrays_are_bounded),
    ("action param caps use UTF-8 bytes and unserializable params fail closed", action_param_caps_use_utf8_bytes_and_unserializable_params_fail_closed),
    ("envelope date ranges are real ordered calendar dates", envelope_date_ranges_are_real_ordered_calendar_dates),
    ("identifiers and purposes enforce exact control character boundaries", identifiers_and_purposes_enforce_exact_control_character_boundaries),
    ("whole envelope caps use UTF-8 bytes not UTF-16 length", whole_envelope_caps_use_utf8_bytes_not_utf16_length),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_envelope, "proved") for name, predicate in SPECS]

    variants = (
        ("legacy-object-order", "mutation reconstructing objects loses canonical numeric-like key order and own proto keys", canonical_numeric_like_keys_and_own_proto_keys_are_exact),
        ("array-undefined-dropped", "mutation dropping array holes changes canonical hashes and accepts unsupported roots", canonical_arrays_undefined_fields_and_unsupported_roots_are_exact),
        ("shape-caps-removed", "mutation removing depth key or array shape caps admits denial-of-service parameter trees", parameter_shape_depth_shared_keys_and_arrays_are_bounded),
        ("utf16-param-cap", "mutation measuring params by UTF-16 length admits oversized multibyte action payloads", action_param_caps_use_utf8_bytes_and_unserializable_params_fail_closed),
        ("regex-only-date", "mutation accepting regex-only dates admits impossible or reversed approval ranges", envelope_date_ranges_are_real_ordered_calendar_dates),
        ("control-chars-accepted", "mutation accepting control chars in identifiers or purposes smuggles ambiguous protocol text", identifiers_and_purposes_enforce_exact_control_character_boundaries),
        ("utf16-envelope-cap", "mutation measuring wire envelopes by UTF-16 length admits oversized multibyte envelopes", whole_envelope_caps_use_utf8_bytes_not_utf16_length),
    )
    return [(_check(invariant, predicate, mutation), fmt_envelope, "counterexample") for mutation, invariant, predicate in variants]
