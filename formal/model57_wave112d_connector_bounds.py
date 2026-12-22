"""Model 57 — Wave 112D connector HTTP, schema, redaction, and routing bounds.

Grounding in Wave 112D (PR #347) on origin/main:

- ``connectors/http.ts`` normalizes every connector timeout to an integer in
  ``1..60_000`` ms and adds a timeout abort signal while forcing
  ``redirect: "error"`` without dropping a caller-provided signal.
- ``hubHttp.ts`` reads JSON bodies with declared-length and streaming byte
  ceilings, cancels oversize bodies instead of draining them, releases the
  reader lock, and never parses bytes beyond the cap.
- ``connectors/actionSchemas.ts`` is a closed action schema registry.  Unknown
  keys return the fixed reason ``unknown_key`` with no attacker-controlled key
  or value echo; recipient, subject, body, and account shapes are bounded.
- ``connectors/redact.ts`` removes generic credential assignments, provider
  tokens, private keys, bearer/JWT values, and URL userinfo before excerpts.
- Gmail/calendar connectors validate account binding and date constraints
  before credentials or network.  Account routing is exact in both directions:
  a bound connector does not accept a missing/different account, and an
  unbound request never silently uses a bound account.

Finite scope: response byte caps and recipient counts are scaled down where
needed; production constants are pinned by source anchors.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CONNECTOR_HTTP_MODEL = "wave112d-connector-timeout-redirect-signal-composition-boundary"
CONNECTOR_JSON_MODEL = "wave112d-connector-bounded-json-cancel-release-no-drain-boundary"
CONNECTOR_SCHEMA_MODEL = "wave112d-action-schema-unknown-key-no-echo-and-shape-boundary"
CONNECTOR_REDACT_MODEL = "wave112d-connector-generic-credential-redaction-boundary"
CONNECTOR_ROUTE_MODEL = "wave112d-connector-exact-account-and-date-prevalidation-routing"

# ── Machine 1: connector timeout and RequestInit composition ──────────────

CONNECTOR_DEFAULT_TIMEOUT_MS = 15_000
CONNECTOR_MAX_TIMEOUT_MS = 60_000

# case -> (raw timeout, caller signal present)
CONNECTOR_HTTP_CASES = {
    "default-undefined": (None, False),
    "min-one": (1, False),
    "explicit-default": (15_000, True),
    "max-60000": (60_000, True),
    "zero": (0, False),
    "negative": (-1, False),
    "fraction": (1.5, False),
    "nan": ("nan", False),
    "infinite": ("infinite", False),
    "over-max": (60_001, False),
}

ConnectorHttpMutation = Literal[
    "none",
    "accept-invalid-timeout",
    "omit-timeout-signal",
    "follow-redirect",
    "overwrite-caller-signal",
]


@dataclass(frozen=True)
class ConnectorHttpState:
    case: str
    terminal: bool = False
    outcome: str = ""
    timeout_ms: int | None = None
    redirect_error: bool = False
    timeout_signal: bool = False
    caller_signal: bool = False
    combined_signal: bool = False
    events: tuple[str, ...] = ()


CONNECTOR_HTTP_INITIAL = tuple(ConnectorHttpState(case) for case in CONNECTOR_HTTP_CASES)


def _valid_timeout_value(value) -> bool:
    return type(value) is int and 1 <= value <= CONNECTOR_MAX_TIMEOUT_MS


def connector_http_steps(state: ConnectorHttpState, mutation: ConnectorHttpMutation) -> Iterable[tuple[str, ConnectorHttpState]]:
    if state.terminal:
        return
    raw, caller = CONNECTOR_HTTP_CASES[state.case]
    timeout = CONNECTOR_DEFAULT_TIMEOUT_MS if raw is None else raw
    events = state.events + ("normalize-connector-timeout",)
    valid = _valid_timeout_value(timeout)
    if not valid and mutation != "accept-invalid-timeout":
        yield "reject non integer zero negative nonfinite or over maximum connector timeouts before use", replace(
            state, terminal=True, outcome="error-invalid-timeout", events=events + ("reject-invalid-connector-timeout",)
        )
        return
    if not valid:
        events += ("mutation-accept-invalid-timeout",)

    timeout_signal = mutation != "omit-timeout-signal"
    redirect_error = mutation != "follow-redirect"
    combined = caller and mutation != "overwrite-caller-signal"
    caller_present = caller if mutation != "overwrite-caller-signal" else False
    if not timeout_signal:
        events += ("mutation-omit-timeout-signal",)
    if not redirect_error:
        events += ("mutation-follow-redirect",)
    if caller and not combined:
        events += ("mutation-overwrite-caller-signal",)
    yield "construct one credentialed connector request with timeout composition and redirect error", replace(
        state,
        terminal=True,
        outcome="init",
        timeout_ms=timeout if type(timeout) is int else None,
        redirect_error=redirect_error,
        timeout_signal=timeout_signal,
        caller_signal=caller_present,
        combined_signal=combined,
        events=events + ("compose-abort-signals", "force-redirect-error"),
    )


def invalid_connector_timeouts_are_rejected_before_request_use(state: ConnectorHttpState) -> bool:
    if not state.terminal or state.case not in {"zero", "negative", "fraction", "nan", "infinite", "over-max"}:
        return True
    return state.outcome == "error-invalid-timeout"


def connector_timeout_defaults_and_valid_integers_are_preserved(state: ConnectorHttpState) -> bool:
    if not state.terminal or state.outcome != "init":
        return True
    raw, _ = CONNECTOR_HTTP_CASES[state.case]
    expected = CONNECTOR_DEFAULT_TIMEOUT_MS if raw is None else raw
    return state.timeout_ms == expected and 1 <= state.timeout_ms <= CONNECTOR_MAX_TIMEOUT_MS


def connector_requests_never_follow_credentialed_redirects(state: ConnectorHttpState) -> bool:
    return not state.terminal or state.outcome != "init" or state.redirect_error


def connector_requests_always_carry_a_timeout_abort_signal(state: ConnectorHttpState) -> bool:
    return not state.terminal or state.outcome != "init" or state.timeout_signal


def connector_caller_signals_are_composed_not_overwritten(state: ConnectorHttpState) -> bool:
    if not state.terminal or state.outcome != "init":
        return True
    _, caller = CONNECTOR_HTTP_CASES[state.case]
    return not caller or (state.caller_signal and state.combined_signal)


def fmt_connector_http(state: ConnectorHttpState) -> str:
    return f"connectorhttp[{state.case}, outcome={state.outcome or '-'}, timeout={state.timeout_ms}]"


# ── Machine 2: bounded JSON response reading ──────────────────────────────

JSON_CAP_BYTES = 8  # finite witness for the production per-response byte caps

# case -> (declared length or None, chunk sizes, JSON valid)
JSON_CASES = {
    "declared-valid": (6, (4, 2), True),
    "declared-oversize": (JSON_CAP_BYTES + 1, (4, 4, 4), True),
    "undeclared-valid": (None, (4, 2), True),
    "undeclared-oversize": (None, (4, 4, 1), True),
    "malformed-json": (6, (4, 2), False),
}

ConnectorJsonMutation = Literal[
    "none",
    "ignore-declared-length",
    "drain-oversize",
    "cancel-but-continue",
    "leak-reader-lock",
]


@dataclass(frozen=True)
class ConnectorJsonState:
    case: str
    stage: str = "headers"
    chunks: tuple[int, ...] | None = None
    retained_bytes: int = 0
    total_seen_bytes: int = 0
    pulls: int = 0
    post_cancel_pulls: int = 0
    canceled: bool = False
    parsed_count: int = 0
    terminal: bool = False
    outcome: str = ""
    lock_released: bool = False
    events: tuple[str, ...] = ()


CONNECTOR_JSON_INITIAL = tuple(
    ConnectorJsonState(case, chunks=JSON_CASES[case][1]) for case in JSON_CASES
)


def _finish_json(state: ConnectorJsonState, outcome: str, events: tuple[str, ...], mutation: ConnectorJsonMutation) -> ConnectorJsonState:
    return replace(
        state,
        stage="done",
        terminal=True,
        outcome=outcome,
        lock_released=mutation != "leak-reader-lock",
        events=events + ("release-reader-lock" if mutation != "leak-reader-lock" else "mutation-leak-reader-lock",),
    )


def connector_json_steps(state: ConnectorJsonState, mutation: ConnectorJsonMutation) -> Iterable[tuple[str, ConnectorJsonState]]:
    if state.terminal:
        return
    declared, _, json_valid = JSON_CASES[state.case]
    events = state.events
    if state.stage == "headers":
        events += ("inspect-content-length",)
        if declared is not None and declared > JSON_CAP_BYTES and mutation != "ignore-declared-length":
            yield "cancel a declared oversize response before the first body pull", _finish_json(
                replace(state, canceled=True, events=events + ("declared-oversize", "cancel-body-before-pull")),
                "error-too-large",
                events + ("declared-oversize", "cancel-body-before-pull"),
                mutation,
            )
            return
        if declared is not None and declared > JSON_CAP_BYTES:
            events += ("mutation-ignore-declared-length",)
        yield "start streaming a response whose declared length is inside the cap", replace(
            state, stage="reading", events=events + ("acquire-reader",)
        )
        return

    if state.stage != "reading":
        return
    if state.canceled and mutation != "cancel-but-continue":
        yield "finish immediately after cancellation without pulling another chunk", _finish_json(
            state, "error-too-large", state.events, mutation
        )
        return
    if not state.chunks:
        if not json_valid:
            yield "reject malformed bounded JSON after the stream closes", _finish_json(
                state, "error-malformed-json", state.events + ("parse-bounded-json", "reject-malformed-json"), mutation
            )
            return
        yield "parse exactly one bounded JSON document after the stream closes", _finish_json(
            replace(state, parsed_count=state.parsed_count + 1),
            "parsed",
            state.events + ("parse-bounded-json",),
            mutation,
        )
        return

    size = state.chunks[0]
    rest = state.chunks[1:]
    total = state.total_seen_bytes + size
    post_cancel_pulls = state.post_cancel_pulls + (1 if state.canceled else 0)
    events = state.events + (f"pull-chunk:{size}",)
    if total > JSON_CAP_BYTES and mutation not in {"drain-oversize", "cancel-but-continue"}:
        yield "cancel the stream at the first chunk that crosses the byte cap without retaining it", _finish_json(
            replace(
                state,
                chunks=rest,
                total_seen_bytes=total,
                pulls=state.pulls + 1,
                post_cancel_pulls=post_cancel_pulls,
                canceled=True,
                events=events + ("stream-crosses-byte-cap", "cancel-reader"),
            ),
            "error-too-large",
            events + ("stream-crosses-byte-cap", "cancel-reader"),
            mutation,
        )
        return

    retained = state.retained_bytes + size
    if total > JSON_CAP_BYTES and mutation == "drain-oversize":
        events += ("mutation-drain-oversize",)
    if state.canceled and mutation == "cancel-but-continue":
        events += ("mutation-cancel-but-continue",)
    yield "retain one in-cap chunk and continue the bounded stream", replace(
        state,
        chunks=rest,
        retained_bytes=retained,
        total_seen_bytes=total,
        pulls=state.pulls + 1,
        post_cancel_pulls=post_cancel_pulls,
        events=events,
    )


def declared_oversize_connector_responses_are_canceled_before_any_pull(state: ConnectorJsonState) -> bool:
    if not state.terminal or state.case != "declared-oversize":
        return True
    return state.canceled and state.pulls == 0 and state.retained_bytes == 0


def streaming_oversize_connector_responses_are_canceled_without_drain(state: ConnectorJsonState) -> bool:
    if not state.terminal or state.case != "undeclared-oversize":
        return True
    return state.canceled and state.retained_bytes < state.total_seen_bytes and state.post_cancel_pulls == 0


def connector_json_retained_bytes_never_exceed_the_cap(state: ConnectorJsonState) -> bool:
    return state.retained_bytes <= JSON_CAP_BYTES


def oversize_connector_json_is_never_parsed(state: ConnectorJsonState) -> bool:
    if state.case not in {"declared-oversize", "undeclared-oversize"}:
        return True
    return state.parsed_count == 0 and state.outcome != "parsed"


def connector_json_reader_lock_is_released_on_every_terminal_path(state: ConnectorJsonState) -> bool:
    return not state.terminal or state.lock_released


def valid_bounded_connector_json_parses_exactly_once(state: ConnectorJsonState) -> bool:
    if not state.terminal or state.case not in {"declared-valid", "undeclared-valid"}:
        return True
    return state.outcome == "parsed" and state.parsed_count == 1


def fmt_connector_json(state: ConnectorJsonState) -> str:
    return f"connectorjson[{state.case}, outcome={state.outcome or '-'}, retained={state.retained_bytes}, pulls={state.pulls}]"


# ── Machine 3: action schema unknown keys and bounded shapes ──────────────

# case dimensions cover the finite validator branches relevant to Wave 112D.
SCHEMA_CASES = {
    "valid": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                  to_count=1, email_valid=True, subject_len=20, subject_control=False,
                  body_bytes=100, body_control=False, account_valid=True),
    "unknown-secret-control-key": dict(object=True, action_known=True, unknown=True, secret_key=True, control_key=True,
                                       to_count=1, email_valid=True, subject_len=20, subject_control=False,
                                       body_bytes=100, body_control=False, account_valid=True),
    "empty-to": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                     to_count=0, email_valid=True, subject_len=20, subject_control=False,
                     body_bytes=100, body_control=False, account_valid=True),
    "too-many-to": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                        to_count=21, email_valid=True, subject_len=20, subject_control=False,
                        body_bytes=100, body_control=False, account_valid=True),
    "invalid-email": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                          to_count=1, email_valid=False, subject_len=20, subject_control=False,
                          body_bytes=100, body_control=False, account_valid=True),
    "subject-control": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                            to_count=1, email_valid=True, subject_len=20, subject_control=True,
                            body_bytes=100, body_control=False, account_valid=True),
    "subject-too-long": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                             to_count=1, email_valid=True, subject_len=201, subject_control=False,
                             body_bytes=100, body_control=False, account_valid=True),
    "body-too-large": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                           to_count=1, email_valid=True, subject_len=20, subject_control=False,
                           body_bytes=33 * 1024, body_control=False, account_valid=True),
    "body-control": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                         to_count=1, email_valid=True, subject_len=20, subject_control=False,
                         body_bytes=100, body_control=True, account_valid=True),
    "bad-account": dict(object=True, action_known=True, unknown=False, secret_key=False, control_key=False,
                        to_count=1, email_valid=True, subject_len=20, subject_control=False,
                        body_bytes=100, body_control=False, account_valid=False),
    "unknown-action": dict(object=True, action_known=False, unknown=False, secret_key=False, control_key=False,
                           to_count=1, email_valid=True, subject_len=20, subject_control=False,
                           body_bytes=100, body_control=False, account_valid=True),
    "params-array": dict(object=False, action_known=True, unknown=False, secret_key=False, control_key=False,
                         to_count=1, email_valid=True, subject_len=20, subject_control=False,
                         body_bytes=100, body_control=False, account_valid=True),
}

ConnectorSchemaMutation = Literal[
    "none",
    "echo-unknown-key",
    "allow-unknown-key",
    "skip-content-bounds",
    "accept-unknown-action",
]


@dataclass(frozen=True)
class ConnectorSchemaState:
    case: str
    terminal: bool = False
    ok: bool = False
    reason: str = ""
    reason_has_secret: bool = False
    reason_has_control: bool = False
    events: tuple[str, ...] = ()


CONNECTOR_SCHEMA_INITIAL = tuple(ConnectorSchemaState(case) for case in SCHEMA_CASES)


def connector_schema_steps(state: ConnectorSchemaState, mutation: ConnectorSchemaMutation) -> Iterable[tuple[str, ConnectorSchemaState]]:
    if state.terminal:
        return
    dim = SCHEMA_CASES[state.case]
    events = state.events + ("normalize-action-name", "lookup-action-schema")
    if not dim["action_known"] and mutation != "accept-unknown-action":
        yield "reject actions without an explicit registered schema", replace(
            state, terminal=True, reason="no_schema", events=events + ("reject-no-schema",)
        )
        return
    if not dim["object"]:
        yield "reject non object params before key validation", replace(
            state, terminal=True, reason="params_not_object", events=events + ("reject-params-not-object",)
        )
        return

    if dim["unknown"]:
        if mutation == "allow-unknown-key":
            events += ("mutation-allow-unknown-key",)
        else:
            reason = "unknown_key"
            if mutation == "echo-unknown-key":
                reason = "unknown_key:SECRET\nINJECTION"
            yield "reject unknown action keys with one fixed non echoing reason", replace(
                state,
                terminal=True,
                reason=reason,
                reason_has_secret=mutation == "echo-unknown-key" and dim["secret_key"],
                reason_has_control=mutation == "echo-unknown-key" and dim["control_key"],
                events=events + ("scan-closed-key-allowlist", "reject-unknown-key"),
            )
            return

    skip_bounds = mutation == "skip-content-bounds"
    reason = ""
    if dim["to_count"] < 1 or dim["to_count"] > 20 or not dim["email_valid"]:
        reason = "to_count" if dim["to_count"] < 1 or dim["to_count"] > 20 else "to_invalid_email"
    elif not 1 <= dim["subject_len"] <= 200:
        reason = "subject_length"
    elif dim["subject_control"]:
        reason = "subject_control_chars"
    elif dim["body_bytes"] < 1:
        reason = "body_empty"
    elif dim["body_bytes"] > 32 * 1024:
        reason = "body_too_large"
    elif dim["body_control"]:
        reason = "body_control_chars"
    elif not dim["account_valid"]:
        reason = "account_invalid"
    if reason and not skip_bounds:
        yield "reject bounded recipient subject body and account shapes with mechanical reasons", replace(
            state, terminal=True, reason=reason, events=events + (f"reject-{reason}",)
        )
        return
    if reason:
        events += ("mutation-skip-content-bounds",)
    yield "accept only closed schema valid gmail send params", replace(
        state, terminal=True, ok=True, events=events + ("accept-valid-action-params",)
    )


def unknown_action_keys_use_fixed_unknown_key_without_echo_or_control_chars(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case != "unknown-secret-control-key":
        return True
    return state.reason == "unknown_key" and not state.reason_has_secret and not state.reason_has_control and not state.ok


def action_unknown_keys_never_pass_the_closed_schema(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case != "unknown-secret-control-key":
        return True
    return not state.ok


def action_recipient_lists_are_bounded_and_email_shaped(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case not in {"empty-to", "too-many-to", "invalid-email"}:
        return True
    return not state.ok and state.reason in {"to_count", "to_invalid_email"}


def action_subjects_are_bounded_and_control_free(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case not in {"subject-control", "subject-too-long"}:
        return True
    return not state.ok and state.reason in {"subject_control_chars", "subject_length"}


def action_bodies_are_nonempty_bounded_and_control_free(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case not in {"body-too-large", "body-control"}:
        return True
    return not state.ok and state.reason in {"body_too_large", "body_control_chars"}


def action_account_names_are_exact_bounded_shapes(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case != "bad-account":
        return True
    return not state.ok and state.reason == "account_invalid"


def unregistered_actions_and_nonobject_params_fail_closed(state: ConnectorSchemaState) -> bool:
    if not state.terminal or state.case not in {"unknown-action", "params-array"}:
        return True
    return not state.ok and state.reason in {"no_schema", "params_not_object"}


def valid_action_params_pass_only_when_every_shape_boundary_holds(state: ConnectorSchemaState) -> bool:
    if not state.terminal:
        return True
    return state.ok if state.case == "valid" else not state.ok


def fmt_connector_schema(state: ConnectorSchemaState) -> str:
    return f"schema[{state.case}, ok={state.ok}, reason={state.reason or '-'}]"


# ── Machine 4: generic credential redaction ───────────────────────────────

# case -> (secret shape, secret text length before redaction)
REDACT_CASES = {
    "token-assignment": ("assignment", 40),
    "cookie-assignment": ("assignment", 40),
    "authorization-assignment": ("assignment", 40),
    "private-key-assignment": ("assignment", 40),
    "access-token-assignment": ("assignment", 40),
    "client-secret-assignment": ("assignment", 40),
    "jwt": ("provider", 80),
    "bearer": ("provider", 80),
    "pem-private-key": ("provider", 200),
    "google-token": ("provider", 80),
    "url-userinfo": ("userinfo", 60),
    "long-excerpt": ("assignment", 500),
}

ConnectorRedactMutation = Literal[
    "none",
    "miss-assignment-key",
    "miss-provider-token",
    "miss-userinfo",
    "no-excerpt-cap",
]

REDACT_EXcerpt_CAP = 200


@dataclass(frozen=True)
class ConnectorRedactState:
    case: str
    terminal: bool = False
    secret_leaked: bool = False
    redaction_marker: bool = False
    output_len: int = 0
    events: tuple[str, ...] = ()


CONNECTOR_REDACT_INITIAL = tuple(ConnectorRedactState(case) for case in REDACT_CASES)


def connector_redact_steps(state: ConnectorRedactState, mutation: ConnectorRedactMutation) -> Iterable[tuple[str, ConnectorRedactState]]:
    if state.terminal:
        return
    shape, length = REDACT_CASES[state.case]
    leak = (
        (shape == "assignment" and mutation == "miss-assignment-key")
        or (shape == "provider" and mutation == "miss-provider-token")
        or (shape == "userinfo" and mutation == "miss-userinfo")
    )
    output_len = length if mutation == "no-excerpt-cap" else min(length, REDACT_EXcerpt_CAP)
    yield "redact generic credentials and provider token shapes before bounded excerpts", replace(
        state,
        terminal=True,
        secret_leaked=leak,
        redaction_marker=not leak,
        output_len=output_len,
        events=state.events + ("redact-secret-assignments", "redact-provider-tokens", "bound-excerpt"),
    )


def credential_assignments_never_leak_before_connector_excerpts(state: ConnectorRedactState) -> bool:
    if not state.terminal or REDACT_CASES[state.case][0] != "assignment":
        return True
    return not state.secret_leaked and state.redaction_marker


def provider_tokens_private_keys_bearers_and_jwts_never_leak(state: ConnectorRedactState) -> bool:
    if not state.terminal or REDACT_CASES[state.case][0] != "provider":
        return True
    return not state.secret_leaked and state.redaction_marker


def url_userinfo_credentials_never_leak(state: ConnectorRedactState) -> bool:
    if not state.terminal or REDACT_CASES[state.case][0] != "userinfo":
        return True
    return not state.secret_leaked and state.redaction_marker


def connector_excerpts_are_length_bounded_after_redaction(state: ConnectorRedactState) -> bool:
    return not state.terminal or state.output_len <= REDACT_EXcerpt_CAP


def fmt_connector_redact(state: ConnectorRedactState) -> str:
    return f"redact[{state.case}, leaked={state.secret_leaked}, len={state.output_len}]"


# ── Machine 5: exact account routing and date prevalidation ───────────────

# case -> (connector account, param account, date valid, connector kind)
ROUTE_CASES = {
    "gmail-exact-work": ("work", "work", True, "gmail"),
    "gmail-bound-param-missing": ("work", None, True, "gmail"),
    "gmail-unbound-param-work": (None, "work", True, "gmail"),
    "gmail-work-param-other": ("work", "other", True, "gmail"),
    "gmail-work-param-prefixed": ("work", "work-other", True, "gmail"),
    "gmail-unbound-both": (None, None, True, "gmail"),
    "registry-unbound-request": ("registry-unbound", None, True, "registry"),
    "registry-exact-second": ("registry-exact", "work", True, "registry"),
    "calendar-valid-date": (None, None, True, "calendar"),
    "calendar-bad-x": (None, None, False, "calendar"),
    "calendar-bad-feb30": (None, None, False, "calendar"),
    "receipt-bad-newline": (None, None, False, "receipt"),
    "receipt-valid": (None, None, True, "receipt"),
}

ConnectorRouteMutation = Literal[
    "none",
    "default-first-account",
    "loose-account-prefix",
    "network-before-validation",
    "credentials-before-validation",
    "dateparse-only",
]


@dataclass(frozen=True)
class ConnectorRouteState:
    case: str
    terminal: bool = False
    outcome: str = ""
    selected_account: str | None = None
    credential_loaded: bool = False
    network_called: bool = False
    events: tuple[str, ...] = ()


CONNECTOR_ROUTE_INITIAL = tuple(ConnectorRouteState(case) for case in ROUTE_CASES)


def connector_route_steps(state: ConnectorRouteState, mutation: ConnectorRouteMutation) -> Iterable[tuple[str, ConnectorRouteState]]:
    if state.terminal:
        return
    connector_account, param_account, date_valid, kind = ROUTE_CASES[state.case]
    events = state.events + ("validate-action-or-date-constraints",)
    date_accepted = date_valid or mutation == "dateparse-only"
    if mutation == "network-before-validation":
        events += ("mutation-network-before-validation", "network-call")
        yield "mutation: call network before constraint validation", replace(
            state,
            terminal=True,
            outcome="network-before-validation",
            network_called=True,
            events=events,
        )
        return
    if not date_accepted:
        yield "reject malformed date constraints before credentials or network", replace(
            state, terminal=True, outcome="error-invalid-date", events=events + ("reject-invalid-date-before-credential-network",)
        )
        return

    if kind == "registry":
        if mutation == "default-first-account":
            selected = "decoy-bound"
            events += ("mutation-default-first-account",)
        elif connector_account == "registry-unbound":
            selected = None
        else:
            selected = param_account
        yield "route registry requests only to exact account or truly unbound connectors", replace(
            state,
            terminal=True,
            outcome="routed",
            selected_account=selected,
            events=events + ("select-exact-account-connector",),
        )
        return

    exact = connector_account == param_account
    if mutation == "loose-account-prefix" and connector_account and param_account:
        exact = connector_account.startswith(param_account) or param_account.startswith(connector_account)
    if mutation == "default-first-account" and param_account is None:
        exact = True
        connector_account = "decoy-bound"
        events += ("mutation-default-first-account",)
    if not exact:
        yield "reject missing or different account binding before credentials or network", replace(
            state, terminal=True, outcome="unknown_account", selected_account=connector_account,
            events=events + ("reject-unknown-account-before-credential-network",)
        )
        return

    if mutation == "credentials-before-validation":
        events = ("load-credential",) + events + ("mutation-credentials-before-validation",)
    else:
        events += ("load-credential-after-validation",)
    events += ("network-call-after-credential",)
    yield "load the exactly bound credential and only then make the connector network call", replace(
        state,
        terminal=True,
        outcome="executed",
        selected_account=connector_account,
        credential_loaded=True,
        network_called=True,
        events=events,
    )


def connector_account_binding_is_exact_in_both_directions(state: ConnectorRouteState) -> bool:
    if not state.terminal or ROUTE_CASES[state.case][3] != "gmail" or state.outcome != "executed":
        return True
    connector_account, param_account, _, _ = ROUTE_CASES[state.case]
    return connector_account == param_account and state.selected_account == connector_account


def connector_account_mismatch_never_touches_credentials_or_network(state: ConnectorRouteState) -> bool:
    if not state.terminal or state.outcome != "unknown_account":
        return True
    return not state.credential_loaded and not state.network_called


def connector_registry_never_substitutes_a_bound_or_decoy_account(state: ConnectorRouteState) -> bool:
    if not state.terminal or ROUTE_CASES[state.case][3] != "registry":
        return True
    connector_account, param_account, _, _ = ROUTE_CASES[state.case]
    expected = None if connector_account == "registry-unbound" else param_account
    return state.selected_account == expected


def malformed_connector_date_constraints_never_touch_credentials_or_network(state: ConnectorRouteState) -> bool:
    if not state.terminal or ROUTE_CASES[state.case][2] is not False:
        return True
    return state.outcome == "error-invalid-date" and not state.credential_loaded and not state.network_called


def connector_validation_precedes_credential_loading(state: ConnectorRouteState) -> bool:
    if not state.terminal or not state.credential_loaded:
        return True
    if "mutation-credentials-before-validation" in state.events:
        return False
    validation_events = ("validate-action-or-date-constraints",)
    credential_events = ("load-credential-after-validation", "load-credential")
    validation_positions = [state.events.index(event) for event in validation_events if event in state.events]
    credential_positions = [state.events.index(event) for event in credential_events if event in state.events]
    return bool(validation_positions and credential_positions and validation_positions[0] < credential_positions[0])


def connector_network_calls_follow_validation_and_credential_loading(state: ConnectorRouteState) -> bool:
    if not state.terminal or not state.network_called:
        return True
    if "mutation-network-before-validation" in state.events:
        return False
    network_events = [index for index, event in enumerate(state.events) if event == "network-call-after-credential"]
    credential_events = [index for index, event in enumerate(state.events) if event in {"load-credential-after-validation", "load-credential"}]
    return bool(network_events and credential_events and credential_events[0] < network_events[0])


def valid_connector_constraints_can_execute_after_all_prevalidation(state: ConnectorRouteState) -> bool:
    if not state.terminal or state.case not in {"gmail-exact-work", "gmail-unbound-both", "calendar-valid-date", "receipt-valid"}:
        return True
    return state.outcome == "executed" and state.credential_loaded and state.network_called


def fmt_connector_route(state: ConnectorRouteState) -> str:
    return f"route[{state.case}, outcome={state.outcome or '-'}, account={state.selected_account}]"


# ── Check wiring ───────────────────────────────────────────────────────────


def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


CONNECTOR_HTTP_SPECS = (
    ("invalid connector timeouts are rejected before request use", invalid_connector_timeouts_are_rejected_before_request_use),
    ("connector timeout defaults and valid integers are preserved", connector_timeout_defaults_and_valid_integers_are_preserved),
    ("connector requests never follow credentialed redirects", connector_requests_never_follow_credentialed_redirects),
    ("connector requests always carry a timeout abort signal", connector_requests_always_carry_a_timeout_abort_signal),
    ("connector caller signals are composed not overwritten", connector_caller_signals_are_composed_not_overwritten),
)

CONNECTOR_JSON_SPECS = (
    ("declared oversize connector responses are canceled before any pull", declared_oversize_connector_responses_are_canceled_before_any_pull),
    ("streaming oversize connector responses are canceled without drain", streaming_oversize_connector_responses_are_canceled_without_drain),
    ("connector JSON retained bytes never exceed the cap", connector_json_retained_bytes_never_exceed_the_cap),
    ("oversize connector JSON is never parsed", oversize_connector_json_is_never_parsed),
    ("connector JSON reader lock is released on every terminal path", connector_json_reader_lock_is_released_on_every_terminal_path),
    ("valid bounded connector JSON parses exactly once", valid_bounded_connector_json_parses_exactly_once),
)

CONNECTOR_SCHEMA_SPECS = (
    ("unknown action keys use fixed unknown_key without echo or control chars", unknown_action_keys_use_fixed_unknown_key_without_echo_or_control_chars),
    ("unknown action keys never pass the closed schema", action_unknown_keys_never_pass_the_closed_schema),
    ("action recipient lists are bounded and email shaped", action_recipient_lists_are_bounded_and_email_shaped),
    ("action subjects are bounded and control free", action_subjects_are_bounded_and_control_free),
    ("action bodies are nonempty bounded and control free", action_bodies_are_nonempty_bounded_and_control_free),
    ("action account names are exact bounded shapes", action_account_names_are_exact_bounded_shapes),
    ("unregistered actions and nonobject params fail closed", unregistered_actions_and_nonobject_params_fail_closed),
    ("valid action params pass only when every shape boundary holds", valid_action_params_pass_only_when_every_shape_boundary_holds),
)

CONNECTOR_REDACT_SPECS = (
    ("credential assignments never leak before connector excerpts", credential_assignments_never_leak_before_connector_excerpts),
    ("provider tokens private keys bearers and JWTs never leak", provider_tokens_private_keys_bearers_and_jwts_never_leak),
    ("URL userinfo credentials never leak", url_userinfo_credentials_never_leak),
    ("connector excerpts are length bounded after redaction", connector_excerpts_are_length_bounded_after_redaction),
)

CONNECTOR_ROUTE_SPECS = (
    ("connector account binding is exact in both directions", connector_account_binding_is_exact_in_both_directions),
    ("connector account mismatch never touches credentials or network", connector_account_mismatch_never_touches_credentials_or_network),
    ("connector registry never substitutes a bound or decoy account", connector_registry_never_substitutes_a_bound_or_decoy_account),
    ("malformed connector date constraints never touch credentials or network", malformed_connector_date_constraints_never_touch_credentials_or_network),
    ("connector validation precedes credential loading", connector_validation_precedes_credential_loading),
    ("connector network calls follow validation and credential loading", connector_network_calls_follow_validation_and_credential_loading),
    ("valid connector constraints can execute after all prevalidation", valid_connector_constraints_can_execute_after_all_prevalidation),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(CONNECTOR_HTTP_MODEL, name, CONNECTOR_HTTP_INITIAL, connector_http_steps, predicate), fmt_connector_http, "proved")
            for name, predicate in CONNECTOR_HTTP_SPECS
        ]
        checks.extend(
            (_check(CONNECTOR_JSON_MODEL, name, CONNECTOR_JSON_INITIAL, connector_json_steps, predicate), fmt_connector_json, "proved")
            for name, predicate in CONNECTOR_JSON_SPECS
        )
        checks.extend(
            (_check(CONNECTOR_SCHEMA_MODEL, name, CONNECTOR_SCHEMA_INITIAL, connector_schema_steps, predicate), fmt_connector_schema, "proved")
            for name, predicate in CONNECTOR_SCHEMA_SPECS
        )
        checks.extend(
            (_check(CONNECTOR_REDACT_MODEL, name, CONNECTOR_REDACT_INITIAL, connector_redact_steps, predicate), fmt_connector_redact, "proved")
            for name, predicate in CONNECTOR_REDACT_SPECS
        )
        checks.extend(
            (_check(CONNECTOR_ROUTE_MODEL, name, CONNECTOR_ROUTE_INITIAL, connector_route_steps, predicate), fmt_connector_route, "proved")
            for name, predicate in CONNECTOR_ROUTE_SPECS
        )
        return checks

    checks = []
    http_variants = (
        ("accept-invalid-timeout", "mutation accepting invalid connector timeouts removes the finite execution bound", invalid_connector_timeouts_are_rejected_before_request_use),
        ("omit-timeout-signal", "mutation omitting the timeout signal lets connector requests hang", connector_requests_always_carry_a_timeout_abort_signal),
        ("follow-redirect", "mutation following redirects can carry credentials to an attacker controlled origin", connector_requests_never_follow_credentialed_redirects),
        ("overwrite-caller-signal", "mutation overwriting the caller signal breaks composed cancellation", connector_caller_signals_are_composed_not_overwritten),
    )
    checks.extend(
        (_check(CONNECTOR_HTTP_MODEL, invariant, CONNECTOR_HTTP_INITIAL, connector_http_steps, predicate, mutation), fmt_connector_http, "counterexample")
        for mutation, invariant, predicate in http_variants
    )
    json_variants = (
        ("ignore-declared-length", "mutation ignoring declared length delays cancellation and drains attacker bytes", declared_oversize_connector_responses_are_canceled_before_any_pull),
        ("drain-oversize", "mutation draining oversize streams defeats the memory ceiling", connector_json_retained_bytes_never_exceed_the_cap),
        ("cancel-but-continue", "mutation pulling after cancellation violates immediate stop semantics", streaming_oversize_connector_responses_are_canceled_without_drain),
        ("leak-reader-lock", "mutation leaking the reader lock retains response resources", connector_json_reader_lock_is_released_on_every_terminal_path),
    )
    checks.extend(
        (_check(CONNECTOR_JSON_MODEL, invariant, CONNECTOR_JSON_INITIAL, connector_json_steps, predicate, mutation), fmt_connector_json, "counterexample")
        for mutation, invariant, predicate in json_variants
    )
    schema_variants = (
        ("echo-unknown-key", "mutation echoing unknown keys leaks attacker controlled text into durable reasons", unknown_action_keys_use_fixed_unknown_key_without_echo_or_control_chars),
        ("allow-unknown-key", "mutation allowing unknown keys violates closed schema validation", action_unknown_keys_never_pass_the_closed_schema),
        ("skip-content-bounds", "mutation skipping content bounds admits control or oversized action payloads", action_subjects_are_bounded_and_control_free),
        ("accept-unknown-action", "mutation accepting unregistered actions bypasses explicit schema ownership", unregistered_actions_and_nonobject_params_fail_closed),
    )
    checks.extend(
        (_check(CONNECTOR_SCHEMA_MODEL, invariant, CONNECTOR_SCHEMA_INITIAL, connector_schema_steps, predicate, mutation), fmt_connector_schema, "counterexample")
        for mutation, invariant, predicate in schema_variants
    )
    redact_variants = (
        ("miss-assignment-key", "mutation missing a generic credential assignment leaks secrets", credential_assignments_never_leak_before_connector_excerpts),
        ("miss-provider-token", "mutation missing provider token shapes leaks bearer or key material", provider_tokens_private_keys_bearers_and_jwts_never_leak),
        ("miss-userinfo", "mutation missing URL userinfo leaks embedded credentials", url_userinfo_credentials_never_leak),
        ("no-excerpt-cap", "mutation removing the excerpt cap expands disclosure surface", connector_excerpts_are_length_bounded_after_redaction),
    )
    checks.extend(
        (_check(CONNECTOR_REDACT_MODEL, invariant, CONNECTOR_REDACT_INITIAL, connector_redact_steps, predicate, mutation), fmt_connector_redact, "counterexample")
        for mutation, invariant, predicate in redact_variants
    )
    route_variants = (
        ("default-first-account", "mutation falling back to the first account uses the wrong credential", connector_registry_never_substitutes_a_bound_or_decoy_account),
        ("loose-account-prefix", "mutation matching account prefixes confuses identities", connector_account_binding_is_exact_in_both_directions),
        ("network-before-validation", "mutation networking before validation sends attacker input outside the boundary", connector_network_calls_follow_validation_and_credential_loading),
        ("credentials-before-validation", "mutation loading credentials before validation reverses failclosed order", connector_validation_precedes_credential_loading),
        ("dateparse-only", "mutation using lenient date parsing admits malformed connector constraints", malformed_connector_date_constraints_never_touch_credentials_or_network),
    )
    checks.extend(
        (_check(CONNECTOR_ROUTE_MODEL, invariant, CONNECTOR_ROUTE_INITIAL, connector_route_steps, predicate, mutation), fmt_connector_route, "counterexample")
        for mutation, invariant, predicate in route_variants
    )
    return checks
