"""Model 52 — Wave 107D Magpie discovery parsing, loopback, and emission bounds.

Grounding in Wave 107D (PR #331) on origin/main:

- ``workers/xmtp-member/src/helper/knownAgents.ts`` bounds Magpie row parsing at
  128 rows, 1,024 characters per line, 64 characters per display name, and 80
  characters per retained model id.  Rows without a final ``~`` or ``/`` config
  path, rows whose model column says detection failed, and unmanaged provider
  markers never become managed gateway models.
- ``magpieGatewayBaseUrl`` accepts only exact loopback textual addresses
  (``localhost``, ``[::1]``, bare ``::1``, or valid 127/8 IPv4) with an optional
  numeric port in 1..65535.  Scheme, path, whitespace, suffix lookalikes such as
  ``localhost.evil``, bad octets, and out-of-range ports produce no URL.
- Discovery emits an ``openai-compatible`` Magpie agent only when the row is
  managed, the gateway URL exists, the model survives sanitization, and the
  generated ``magpie:`` key is non-empty and at most 45 characters.  A managed
  row for an already detected known CLI upgrades that entry's login state and
  does not duplicate it.

Finite scope: command execution is represented by its security-relevant output
contract, not by a process scheduler.  Text sanitization is reduced to the
boundary decision of whether a value survives it; the redaction implementation
is outside this finite model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

PARSE_MODEL = "wave107d-magpie-ls-output-bounded-parse-boundary"
GATEWAY_MODEL = "wave107d-magpie-gateway-exact-loopback-url-boundary"
EMISSION_MODEL = "wave107d-magpie-managed-agent-emission-key-boundary"

ParseMutation = Literal[
    "none",
    "row-cap-removed",
    "line-cap-removed",
    "name-cap-removed",
    "model-cap-removed",
    "invalid-row-shape-accepted",
]
GatewayMutation = Literal[
    "none",
    "suffix-host-accepted",
    "bad-ipv4-accepted",
    "scheme-or-bad-port-accepted",
]
EmissionMutation = Literal[
    "none",
    "gateway-optional",
    "unmanaged-row-emitted",
    "key-cap-removed",
    "duplicate-known-entry",
]

MAGPIE_MAX_ROWS = 128
MAGPIE_MAX_LINE_CHARS = 1_024
MAGPIE_MAX_NAME_CHARS = 64
MAGPIE_MAX_MODEL_CHARS = 80
MAGPIE_AGENT_KEY_MAX_CHARS = 45


# ── Machine 1: bounded ``magpie ls`` row parsing ────────────────────────

# case -> (input rows, line chars, name chars, model chars, has config path, marker)
PARSE_CASES = {
    "valid-managed": (1, 180, 20, 20, True, "managed"),
    "exact-bounds": (1, MAGPIE_MAX_LINE_CHARS, MAGPIE_MAX_NAME_CHARS, MAGPIE_MAX_MODEL_CHARS, True, "managed"),
    "overlong-line": (1, MAGPIE_MAX_LINE_CHARS + 1, 20, 20, True, "managed"),
    "overlong-name": (1, 180, MAGPIE_MAX_NAME_CHARS + 1, 20, True, "managed"),
    "overlong-model-dropped": (1, 180, 20, MAGPIE_MAX_MODEL_CHARS + 1, True, "managed"),
    "not-detected": (1, 180, 20, 20, True, "not-detected"),
    "missing-config-path": (1, 180, 20, 20, False, "managed"),
    "rows-129": (129, 180, 20, 20, True, "managed"),
    "provider-unmanaged": (1, 180, 20, 20, True, "provider"),
}


@dataclass(frozen=True)
class MagpieParseState:
    case: str
    stage: str = "input"  # input / terminal
    terminal: bool = False
    output_rows: int = 0
    max_line_accepted: int = 0
    max_name_accepted: int = 0
    max_model_accepted: int = 0
    bad_shape_accepted: bool = False
    not_detected_accepted: bool = False
    overlong_model_retained: bool = False


PARSE_INITIAL = tuple(MagpieParseState(case) for case in PARSE_CASES)


def magpie_parse_steps(state: MagpieParseState, mutation: ParseMutation) -> Iterable[tuple[str, MagpieParseState]]:
    if state.terminal:
        return
    rows_input, line_len, name_len, model_len, has_path, marker = PARSE_CASES[state.case]
    row_slots = rows_input if mutation == "row-cap-removed" else min(rows_input, MAGPIE_MAX_ROWS)
    line_ok = line_len <= MAGPIE_MAX_LINE_CHARS or mutation == "line-cap-removed"
    name_ok = name_len <= MAGPIE_MAX_NAME_CHARS or mutation == "name-cap-removed"
    shape_ok = has_path or mutation == "invalid-row-shape-accepted"
    live_ok = marker != "not-detected" or mutation == "invalid-row-shape-accepted"
    row_accepted = line_ok and name_ok and shape_ok and live_ok
    output_rows = row_slots if row_accepted else 0

    retain_model = marker == "managed" and model_len <= MAGPIE_MAX_MODEL_CHARS
    if mutation == "model-cap-removed" and marker == "managed":
        retain_model = True
    retained_model_len = model_len if row_accepted and retain_model else 0
    yield "parse Magpie rows through the bounded line shape name and model contract", replace(
        state,
        stage="terminal",
        terminal=True,
        output_rows=output_rows,
        max_line_accepted=line_len if row_accepted else 0,
        max_name_accepted=name_len if row_accepted else 0,
        max_model_accepted=retained_model_len,
        bad_shape_accepted=row_accepted and not has_path,
        not_detected_accepted=row_accepted and marker == "not-detected",
        overlong_model_retained=row_accepted and retained_model_len > MAGPIE_MAX_MODEL_CHARS,
    )


def magpie_parsed_rows_never_exceed_128(state: MagpieParseState) -> bool:
    return not state.terminal or state.output_rows <= MAGPIE_MAX_ROWS


def accepted_magpie_rows_respect_line_and_name_bounds(state: MagpieParseState) -> bool:
    if not state.terminal:
        return True
    return state.max_line_accepted <= MAGPIE_MAX_LINE_CHARS and state.max_name_accepted <= MAGPIE_MAX_NAME_CHARS


def accepted_magpie_models_are_within_80_chars_or_dropped(state: MagpieParseState) -> bool:
    if not state.terminal:
        return True
    return state.max_model_accepted <= MAGPIE_MAX_MODEL_CHARS and not state.overlong_model_retained


def magpie_rows_require_config_path_and_live_detection(state: MagpieParseState) -> bool:
    if not state.terminal:
        return True
    return not state.bad_shape_accepted and not state.not_detected_accepted


def fmt_magpie_parse(state: MagpieParseState) -> str:
    return (
        f"magpieparse[{state.case}, rows={state.output_rows}, line={state.max_line_accepted}, "
        f"name={state.max_name_accepted}, model={state.max_model_accepted}]"
    )


# ── Machine 2: exact loopback gateway address parsing ───────────────────

# case -> (address text, category, explicit port or None)
GATEWAY_CASES = {
    "localhost": ("localhost", "valid", None),
    "localhost-port": ("localhost:3425", "valid", 3425),
    "ipv4-loopback": ("127.0.0.1", "valid", None),
    "ipv4-other-127-with-port": ("127.7.6.5:3425", "valid", 3425),
    "ipv6-bracket-port": ("[::1]:3425", "valid", 3425),
    "ipv6-bare": ("::1", "valid", None),
    "localhost-evil": ("localhost.evil:3425", "suffix-host", 3425),
    "127-evil": ("127.evil:3425", "suffix-host", 3425),
    "ipv4-octet-256": ("127.0.0.256:3425", "bad-ipv4", 3425),
    "pseudo-127": ("999.127.0.0.1:3425", "bad-ipv4", 3425),
    "port-zero": ("127.0.0.1:0", "bad-port", 0),
    "port-70000": ("127.0.0.1:70000", "bad-port", 70000),
    "scheme-input": ("http://127.0.0.1:3425", "scheme-or-path", 3425),
    "path-input": ("127.0.0.1:3425/v1", "scheme-or-path", 3425),
    "whitespace-input": ("127.0.0.1:3425 ", "bad-text", 3425),
    "too-long-input": ("127.0.0.1:" + "1" * 130, "bad-text", None),
    "empty-input": ("", "bad-text", None),
}


@dataclass(frozen=True)
class GatewayState:
    case: str
    stage: str = "input"  # input / terminal
    terminal: bool = False
    accepted: bool = False
    url: str = ""
    output_loopback: bool = False
    invalid_category_accepted: str = ""
    explicit_port: int = -1


GATEWAY_INITIAL = tuple(GatewayState(case) for case in GATEWAY_CASES)


def _gateway_accepted(category: str, mutation: GatewayMutation) -> bool:
    if category == "valid":
        return True
    if mutation == "suffix-host-accepted" and category == "suffix-host":
        return True
    if mutation == "bad-ipv4-accepted" and category == "bad-ipv4":
        return True
    if mutation == "scheme-or-bad-port-accepted" and category in {"scheme-or-path", "bad-port"}:
        return True
    return False


def gateway_steps(state: GatewayState, mutation: GatewayMutation) -> Iterable[tuple[str, GatewayState]]:
    if state.terminal:
        return
    addr, category, port = GATEWAY_CASES[state.case]
    accepted = _gateway_accepted(category, mutation)
    output_loopback = accepted and category == "valid"
    host = "127.0.0.1" if category == "valid" and addr.startswith("127.") else "localhost" if category == "valid" and addr.startswith("localhost") else "[::1]" if category == "valid" and "1" in addr else "invalid"
    url = f"http://{host}{'' if port is None else f':{port}'}/v1" if accepted else ""
    yield "validate the configured Magpie gateway as exact loopback text before constructing a URL", replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=accepted,
        url=url,
        output_loopback=output_loopback,
        invalid_category_accepted="" if category == "valid" or not accepted else category,
        explicit_port=port if port is not None else -1,
    )


def valid_loopback_gateway_addresses_become_exact_http_v1_urls(state: GatewayState) -> bool:
    if not state.terminal:
        return True
    _addr, category, port = GATEWAY_CASES[state.case]
    if category != "valid":
        return True
    return (
        state.accepted
        and state.output_loopback
        and state.url.startswith("http://")
        and state.url.endswith("/v1")
        and (port is None or f":{port}/v1" in state.url)
    )


def invalid_gateway_text_never_produces_a_url(state: GatewayState) -> bool:
    if not state.terminal:
        return True
    _addr, category, _port = GATEWAY_CASES[state.case]
    if category == "valid":
        return not state.invalid_category_accepted
    return not state.accepted and not state.url and not state.invalid_category_accepted


def accepted_gateway_ports_stay_within_1_to_65535(state: GatewayState) -> bool:
    if not state.terminal or not state.accepted or state.explicit_port < 0:
        return True
    return 1 <= state.explicit_port <= 65535


def fmt_gateway(state: GatewayState) -> str:
    return f"gateway[{state.case}, accepted={state.accepted}, url={state.url or '-'}, invalid={state.invalid_category_accepted or '-'}]"


# ── Machine 3: managed Magpie agent emission ────────────────────────────

# case -> (row model state, gateway state, model survives sanitization, key shape, known CLI presence)
EMISSION_CASES = {
    "other-managed-valid": ("managed", "valid", True, "valid", "none"),
    "other-managed-no-gateway": ("managed", "missing", True, "valid", "none"),
    "other-managed-remote-gateway": ("managed", "remote", True, "valid", "none"),
    "other-unmanaged": ("unmanaged", "valid", True, "valid", "none"),
    "other-unsanitizable-model": ("managed", "valid", False, "valid", "none"),
    "other-key-too-long": ("managed", "valid", True, "too-long", "none"),
    "known-managed-detected": ("managed", "valid", True, "valid", "detected-needs-login"),
    "known-managed-not-detected": ("managed", "valid", True, "valid", "absent"),
}


@dataclass(frozen=True)
class EmissionState:
    case: str
    stage: str = "detect"  # detect / terminal
    terminal: bool = False
    emitted: bool = False
    emitted_key_length: int = 0
    emitted_key_well_formed: bool = False
    emitted_model_length: int = 0
    emission_used_loopback_gateway: bool = False
    emission_used_managed_model: bool = False
    emission_used_sanitized_model: bool = False
    upgraded_known_in_place: bool = False
    duplicate_known_entry: bool = False


EMISSION_INITIAL = tuple(EmissionState(case) for case in EMISSION_CASES)


def emission_steps(state: EmissionState, mutation: EmissionMutation) -> Iterable[tuple[str, EmissionState]]:
    if state.terminal:
        return
    row_model, gateway, model_sanitized, key_shape, known = EMISSION_CASES[state.case]
    managed = row_model == "managed" or mutation == "unmanaged-row-emitted"
    gateway_ok = gateway == "valid" or mutation == "gateway-optional"
    model_ok = model_sanitized
    key_ok = key_shape == "valid" or mutation == "key-cap-removed"
    known_detected = known == "detected-needs-login"
    duplicate_blocked = not known_detected or mutation == "duplicate-known-entry"
    emitted = managed and gateway_ok and model_ok and key_ok and duplicate_blocked
    key_len = MAGPIE_AGENT_KEY_MAX_CHARS + 8 if key_shape == "too-long" else 24
    yield "emit a Magpie gateway agent only from a managed sanitized row with exact loopback configuration", replace(
        state,
        stage="terminal",
        terminal=True,
        emitted=emitted,
        emitted_key_length=key_len if emitted else 0,
        emitted_key_well_formed=emitted and key_shape == "valid",
        emitted_model_length=80 if emitted else 0,
        emission_used_loopback_gateway=emitted and gateway == "valid",
        emission_used_managed_model=emitted and row_model == "managed",
        emission_used_sanitized_model=emitted and model_sanitized,
        upgraded_known_in_place=known_detected and row_model == "managed" and not emitted,
        duplicate_known_entry=emitted and known_detected,
    )


def magpie_agents_require_managed_sanitized_rows_loopback_gateway_and_valid_keys(state: EmissionState) -> bool:
    if not state.terminal:
        return True
    row_model, gateway, model_sanitized, key_shape, _known = EMISSION_CASES[state.case]
    if state.case == "other-managed-valid" or state.case == "known-managed-not-detected":
        positive_ok = state.emitted
    else:
        positive_ok = True
    if not state.emitted:
        return positive_ok
    return (
        positive_ok
        and state.emission_used_managed_model
        and row_model == "managed"
        and state.emission_used_loopback_gateway
        and gateway == "valid"
        and state.emission_used_sanitized_model
        and model_sanitized
        and state.emitted_key_well_formed
        and key_shape == "valid"
        and 0 < state.emitted_key_length <= MAGPIE_AGENT_KEY_MAX_CHARS
        and state.emitted_model_length <= MAGPIE_MAX_MODEL_CHARS
    )


def managed_known_cli_rows_upgrade_in_place_without_duplicate_gateway_entries(state: EmissionState) -> bool:
    if not state.terminal:
        return True
    _row_model, _gateway, _model_sanitized, _key_shape, known = EMISSION_CASES[state.case]
    if known != "detected-needs-login":
        return not state.duplicate_known_entry
    return state.upgraded_known_in_place and not state.emitted and not state.duplicate_known_entry


def fmt_emission(state: EmissionState) -> str:
    return (
        f"magpieemit[{state.case}, emitted={state.emitted}, keylen={state.emitted_key_length}, "
        f"loopback={state.emission_used_loopback_gateway}, duplicate={state.duplicate_known_entry}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _parse_check(invariant: str, predicate, mutation: ParseMutation = "none"):
    return bfs_check(
        model=PARSE_MODEL if mutation == "none" else f"{PARSE_MODEL}/{mutation}",
        invariant=invariant,
        initial=PARSE_INITIAL,
        successors=lambda state: magpie_parse_steps(state, mutation),
        holds=predicate,
    )


def _gateway_check(invariant: str, predicate, mutation: GatewayMutation = "none"):
    return bfs_check(
        model=GATEWAY_MODEL if mutation == "none" else f"{GATEWAY_MODEL}/{mutation}",
        invariant=invariant,
        initial=GATEWAY_INITIAL,
        successors=lambda state: gateway_steps(state, mutation),
        holds=predicate,
    )


def _emission_check(invariant: str, predicate, mutation: EmissionMutation = "none"):
    return bfs_check(
        model=EMISSION_MODEL if mutation == "none" else f"{EMISSION_MODEL}/{mutation}",
        invariant=invariant,
        initial=EMISSION_INITIAL,
        successors=lambda state: emission_steps(state, mutation),
        holds=predicate,
    )


PARSE_SPECS = (
    ("Magpie parsing never emits more than 128 rows", magpie_parsed_rows_never_exceed_128),
    ("accepted Magpie rows respect exact line and display-name bounds", accepted_magpie_rows_respect_line_and_name_bounds),
    ("accepted Magpie models are within 80 characters or dropped", accepted_magpie_models_are_within_80_chars_or_dropped),
    ("Magpie rows require a config path and live detection", magpie_rows_require_config_path_and_live_detection),
)

GATEWAY_SPECS = (
    ("valid loopback Magpie gateways become exact http v1 URLs", valid_loopback_gateway_addresses_become_exact_http_v1_urls),
    ("invalid Magpie gateway text never produces a URL", invalid_gateway_text_never_produces_a_url),
    ("accepted Magpie gateway ports stay within 1 to 65535", accepted_gateway_ports_stay_within_1_to_65535),
)

EMISSION_SPECS = (
    ("Magpie agents require managed sanitized rows loopback gateways and valid keys", magpie_agents_require_managed_sanitized_rows_loopback_gateway_and_valid_keys),
    ("managed known CLI rows upgrade in place without duplicate gateway entries", managed_known_cli_rows_upgrade_in_place_without_duplicate_gateway_entries),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_parse_check(name, predicate), fmt_magpie_parse, "proved") for name, predicate in PARSE_SPECS]
        checks.extend((_gateway_check(name, predicate), fmt_gateway, "proved") for name, predicate in GATEWAY_SPECS)
        checks.extend((_emission_check(name, predicate), fmt_emission, "proved") for name, predicate in EMISSION_SPECS)
        return checks

    parse_variants = (
        ("row-cap-removed", "mutation removing the Magpie row cap emits more than 128 rows", magpie_parsed_rows_never_exceed_128),
        ("line-cap-removed", "mutation accepting overlong Magpie lines breaks the input boundary", accepted_magpie_rows_respect_line_and_name_bounds),
        ("name-cap-removed", "mutation accepting overlong Magpie names breaks the display-name boundary", accepted_magpie_rows_respect_line_and_name_bounds),
        ("model-cap-removed", "mutation retaining overlong Magpie models breaks the model boundary", accepted_magpie_models_are_within_80_chars_or_dropped),
        ("invalid-row-shape-accepted", "mutation accepting pathless or dead Magpie rows breaks row shape validation", magpie_rows_require_config_path_and_live_detection),
    )
    gateway_variants = (
        ("suffix-host-accepted", "mutation accepting loopback-suffix lookalikes creates a non-loopback gateway", invalid_gateway_text_never_produces_a_url),
        ("bad-ipv4-accepted", "mutation accepting malformed 127 text creates a non-loopback gateway", invalid_gateway_text_never_produces_a_url),
        ("scheme-or-bad-port-accepted", "mutation accepting schemes or bad ports breaks the exact gateway boundary", accepted_gateway_ports_stay_within_1_to_65535),
    )
    emission_variants = (
        ("gateway-optional", "mutation emitting without a valid loopback gateway breaks the gateway requirement", magpie_agents_require_managed_sanitized_rows_loopback_gateway_and_valid_keys),
        ("unmanaged-row-emitted", "mutation emitting unmanaged Magpie rows breaks managed-model gating", magpie_agents_require_managed_sanitized_rows_loopback_gateway_and_valid_keys),
        ("key-cap-removed", "mutation removing the Magpie key cap emits an invalid key", magpie_agents_require_managed_sanitized_rows_loopback_gateway_and_valid_keys),
        ("duplicate-known-entry", "mutation duplicating a managed known CLI breaks in-place upgrade", managed_known_cli_rows_upgrade_in_place_without_duplicate_gateway_entries),
    )

    checks = []
    for mutation, invariant, predicate in parse_variants:
        checks.append((_parse_check(invariant, predicate, mutation), fmt_magpie_parse, "counterexample"))
    for mutation, invariant, predicate in gateway_variants:
        checks.append((_gateway_check(invariant, predicate, mutation), fmt_gateway, "counterexample"))
    for mutation, invariant, predicate in emission_variants:
        checks.append((_emission_check(invariant, predicate, mutation), fmt_emission, "counterexample"))
    return checks
