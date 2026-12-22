"""Model 49 — Wave 104D discovery, local gateway, Hub origin, and invite boundaries.

Grounding (real source at origin/main 4996a4b):

- ``workers/xmtp-member/src/helper/knownAgents.ts`` passes discovered version,
  Magpie model, and Magpie display text through ``redactSecrets`` and
  ``cleanDisplayName``, then drops the whole value when an absolute POSIX,
  tilde, or Windows path remains.  Detection keeps ``binaryPath`` only inside
  the supervisor-side ``LocalAgent``.
- ``workers/xmtp-member/src/helper/server.ts`` projects ``/api/agents`` and
  ``/api/agents/rescan`` through ``publicAgents``, which removes exactly the
  ``binaryPath`` property.  ``sendErr`` uses ``publicGatewayReason``:
  ``HelperHttpError`` keeps its contracted closed reason, ``HubError`` becomes
  ``hub_request_failed``, and every unexpected exception becomes
  ``internal_error``.
- ``workers/xmtp-member/src/helper/up.ts`` normalizes CLI and persisted Hub
  origins with the same bare-origin validator.  The validator requires an
  exact http(s) origin shape, parses with ``URL``, rejects credentials,
  non-root paths, query strings, fragments, and backslash path confusion, and
  returns the canonical ``url.origin``.
- ``workers/xmtp-member/src/inviteRegistration.ts`` accepts a bare token or an
  http(s) invite URL.  Query ``invite``/``token`` wins before path extraction;
  a path token is decoded exactly once, and ``decodeURIComponent`` failure is
  folded into the closed CLI reason ``invalid_invite_url``.

Finite scope: hostile text, URL shapes, and file-independent error strings are
represented by boundary-crossing symbolic cases.  The model keeps exact ordering
and exact accept/reject boundaries, but does not attempt to model Unicode or the
WHATWG URL parser character by character.  The finite cases include both sides
of every branch the production code uses to make a security decision.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

DISCOVERY_MODEL = "wave104d-discovery-text-sanitization-boundary"
GATEWAY_MODEL = "wave104d-local-gateway-agent-projection-error-closure"
ORIGIN_MODEL = "wave104d-hub-origin-cli-config-bare-origin-boundary"
INVITE_MODEL = "wave104d-invite-url-percent-decoding-closed-error-boundary"

DiscoveryMutation = Literal[
    "none",
    "secret-redaction-skipped",
    "path-text-pass-through",
    "display-cleaning-skipped",
    "empty-hostile-text-fabricated",
]
GatewayMutation = Literal[
    "none",
    "binarypath-forwarded",
    "public-fields-dropped",
    "hub-status-collapsed",
    "hub-error-message-forwarded",
    "raw-error-reflected",
]
OriginMutation = Literal[
    "none",
    "userinfo-accepted",
    "pathlike-shapes-accepted",
    "non-http-scheme-accepted",
    "backslash-as-host-accepted",
    "config-origin-unvalidated",
]
InviteMutation = Literal[
    "none",
    "urierror-escapes",
    "malformed-kept-raw",
    "path-wins-over-query",
    "double-decode",
    "bare-origin-invented",
]


# ── Machine 1: discovered text sanitization ─────────────────────────────


# case -> (surface, is_string, has_secret, has_host_path, has_control, raw_len, clean_nonempty)
DISCOVERY_CASES = {
    "cli-clean-version": ("cli-version", True, False, False, False, 20, True),
    "cli-secret-version": ("cli-version", True, True, False, False, 70, True),
    "cli-posix-path-version": ("cli-version", True, False, True, False, 72, True),
    "cli-tilde-path-version": ("cli-version", True, False, True, False, 44, True),
    "cli-windows-path-version": ("cli-version", True, False, True, False, 52, True),
    "cli-control-version": ("cli-version", True, False, False, True, 30, True),
    "cli-exact-80-version": ("cli-version", True, False, False, False, 80, True),
    "cli-overlong-version": ("cli-version", True, False, False, False, 120, True),
    "cli-only-control-version": ("cli-version", True, False, False, True, 8, False),
    "cli-nonstring-version": ("cli-version", False, False, False, False, 0, False),
    "magpie-secret-model": ("magpie-model", True, True, False, False, 60, True),
    "magpie-path-model": ("magpie-model", True, False, True, False, 68, True),
    "magpie-control-name": ("magpie-name", True, False, False, True, 70, True),
    "magpie-path-name": ("magpie-name", True, False, True, False, 48, True),
    "magpie-empty-name": ("magpie-name", True, False, False, True, 4, False),
}

DISCOVERY_MAX = {
    "cli-version": 80,
    "magpie-model": 80,
    "magpie-name": 64,
}
EMPTY_OR_NONSTRING_CASES = {"cli-only-control-version", "cli-nonstring-version", "magpie-empty-name"}


@dataclass(frozen=True)
class DiscoveryState:
    case: str
    surface: str
    stage: str = "input"  # input / redacted / cleaned / terminal
    terminal: bool = False
    emitted: bool = False
    value_kind: str = ""  # sanitized / fallback / fabricated / raw
    secret_visible: bool = False
    path_visible: bool = False
    control_visible: bool = False
    output_len: int = 0
    fallback_used: bool = False


DISCOVERY_INITIAL = tuple(
    DiscoveryState(case, DISCOVERY_CASES[case][0])
    for case in DISCOVERY_CASES
)


def _discovery_finish(state: DiscoveryState, **updates) -> DiscoveryState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _discovery_omit(state: DiscoveryState) -> DiscoveryState:
    if state.surface == "magpie-name":
        return _discovery_finish(
            state,
            emitted=True,
            value_kind="fallback",
            fallback_used=True,
            secret_visible=False,
            path_visible=False,
            control_visible=False,
            output_len=len("Magpie Agent"),
        )
    return _discovery_finish(state, emitted=False, value_kind="omitted", output_len=0)


def _discovery_steps(state: DiscoveryState, mutation: DiscoveryMutation) -> Iterable[tuple[str, DiscoveryState]]:
    if state.terminal:
        return
    _surface, is_string, has_secret, has_path, has_control, raw_len, clean_nonempty = DISCOVERY_CASES[state.case]

    if state.stage == "input":
        if not is_string:
            if mutation == "empty-hostile-text-fabricated":
                yield "mutation: non-string probe output is replaced by fabricated display text", _discovery_finish(
                    state,
                    emitted=True,
                    value_kind="fabricated",
                    output_len=12,
                )
            else:
                yield "non-string probe output is omitted before any display or heartbeat use", _discovery_omit(state)
            return
        redacted_secret = has_secret and mutation == "secret-redaction-skipped"
        action = "secret and credential patterns are redacted before display cleaning"
        if redacted_secret:
            action = "mutation: secret and credential patterns survive discovery redaction"
        yield action, replace(
            state,
            stage="redacted",
            secret_visible=redacted_secret,
            output_len=raw_len,
        )
        return

    if state.stage == "redacted":
        max_len = DISCOVERY_MAX[state.surface]
        if mutation == "display-cleaning-skipped":
            cleaned_len = raw_len
            controls = has_control
            nonempty = raw_len > 0
            action = "mutation: control folding Unicode normalization and length capping are skipped"
        else:
            cleaned_len = min(raw_len, max_len)
            controls = False
            nonempty = clean_nonempty
            action = "control characters fold to spaces and the printable value is capped at the surface limit"
        yield action, replace(
            state,
            stage="cleaned",
            control_visible=controls,
            output_len=cleaned_len,
            value_kind="sanitized" if nonempty else "empty",
        )
        return

    if state.stage == "cleaned":
        max_len = DISCOVERY_MAX[state.surface]
        cleaned_len = raw_len if mutation == "display-cleaning-skipped" else min(raw_len, max_len)
        nonempty = (raw_len > 0) if mutation == "display-cleaning-skipped" else clean_nonempty
        if not nonempty:
            yield "empty or control-only discovery text is omitted rather than fabricated", _discovery_omit(state)
            return
        if has_path and mutation != "path-text-pass-through":
            yield "any remaining absolute POSIX tilde or Windows path drops the whole discovered value", _discovery_omit(state)
            return
        if mutation == "empty-hostile-text-fabricated" and state.case in EMPTY_OR_NONSTRING_CASES:
            yield "mutation: hostile empty discovery text becomes attacker-controlled output", _discovery_finish(
                state,
                emitted=True,
                value_kind="fabricated",
                secret_visible=state.secret_visible,
                path_visible=has_path,
                control_visible=state.control_visible,
                output_len=max(1, cleaned_len),
            )
            return
        action = "only bounded printable non-path discovery text is emitted"
        if has_path:
            action = "mutation: discovered text containing a host path is emitted"
        yield action, _discovery_finish(
            state,
            emitted=True,
            value_kind="sanitized" if mutation != "display-cleaning-skipped" else "raw",
            secret_visible=state.secret_visible,
            path_visible=has_path,
            control_visible=state.control_visible,
            output_len=cleaned_len,
        )


def discovery_secrets_never_cross_display_or_heartbeat_boundaries(state: DiscoveryState) -> bool:
    if not state.terminal or not state.emitted or state.value_kind == "fallback":
        return True
    return not state.secret_visible


def discovered_absolute_or_home_paths_drop_the_entire_value(state: DiscoveryState) -> bool:
    if not state.terminal or not state.emitted or state.value_kind == "fallback":
        return True
    return not state.path_visible


def emitted_discovery_text_is_printable_folded_and_within_surface_caps(state: DiscoveryState) -> bool:
    if not state.terminal or not state.emitted or state.value_kind == "fallback":
        return True
    return not state.control_visible and 0 < state.output_len <= DISCOVERY_MAX[state.surface]


def empty_nonstring_or_hostile_discovery_text_is_never_fabricated(state: DiscoveryState) -> bool:
    if not state.terminal or state.case not in EMPTY_OR_NONSTRING_CASES:
        return True
    if state.surface == "magpie-name":
        return not state.emitted or state.value_kind == "fallback"
    return not state.emitted


def fmt_discovery(state: DiscoveryState) -> str:
    return (
        f"discovery[{state.case}/{state.surface}, emitted={state.emitted}/{state.value_kind}, "
        f"secret={state.secret_visible}, path={state.path_visible}, len={state.output_len}]"
    )


# ── Machine 2: /api/agents projection and closed gateway errors ─────────


INTERNAL_AGENT_FIELDS = ("key", "kind", "displayName", "source", "binaryPath", "version", "baseUrl", "model", "loginState")
PUBLIC_AGENT_FIELDS = tuple(field for field in INTERNAL_AGENT_FIELDS if field != "binaryPath")

# case -> (endpoint, outcome, upstream_status)
GATEWAY_CASES = {
    "get-agents-success": ("/api/agents", "success", 200),
    "rescan-success": ("/api/agents/rescan", "success", 200),
    "helper-closed-error": ("/api/agents", "helper-error", 409),
    "hub-503-error": ("/api/agents", "hub-error", 503),
    "hub-nonhttp-status-error": ("/api/agents", "hub-error", 302),
    "unexpected-hostile-error": ("/api/agents", "unexpected-error", 500),
}


@dataclass(frozen=True)
class GatewayState:
    case: str
    endpoint: str
    outcome: str
    stage: str = "invoke"  # invoke / project / classify / terminal
    terminal: bool = False
    status: int = 0
    public_fields: tuple[str, ...] = ()
    binary_key_visible: bool = False
    binary_value_visible: bool = False
    projection_exact: bool = False
    reason: str = ""
    raw_error_visible: bool = False
    secret_visible: bool = False
    host_path_visible: bool = False


GATEWAY_INITIAL = tuple(
    GatewayState(case, endpoint, outcome)
    for case, (endpoint, outcome, _status) in GATEWAY_CASES.items()
)


def _gateway_finish(state: GatewayState, *, status: int, **updates) -> GatewayState:
    return replace(state, stage="terminal", terminal=True, status=status, **updates)


def _gateway_steps(state: GatewayState, mutation: GatewayMutation) -> Iterable[tuple[str, GatewayState]]:
    if state.terminal:
        return
    _endpoint, _outcome, upstream_status = GATEWAY_CASES[state.case]

    if state.stage == "invoke":
        if state.outcome == "success":
            yield "the owner-read endpoint invokes the agent detector or rescan dependency", replace(state, stage="project")
            return
        yield "the dependency throws before any successful agent payload can be assembled", replace(state, stage="classify")
        return

    if state.stage == "project":
        if mutation == "binarypath-forwarded":
            fields = INTERNAL_AGENT_FIELDS
            action = "mutation: the internal binaryPath field is forwarded to the local gateway response"
            exact = False
            visible = True
        elif mutation == "public-fields-dropped":
            fields = tuple(field for field in PUBLIC_AGENT_FIELDS if field != "version")
            action = "mutation: the public projection drops a non-sensitive agent field"
            exact = False
            visible = False
        else:
            fields = PUBLIC_AGENT_FIELDS
            action = "the public projection removes exactly binaryPath and preserves every other agent field"
            exact = True
            visible = False
        yield action, _gateway_finish(
            state,
            status=200,
            public_fields=fields,
            binary_key_visible=visible,
            binary_value_visible=visible,
            host_path_visible=visible,
            projection_exact=exact,
        )
        return

    if state.stage == "classify":
        if state.outcome == "helper-error":
            yield "a HelperHttpError keeps its contracted status and closed snake-case reason", _gateway_finish(
                state,
                status=upstream_status,
                reason="not_paired",
            )
            return
        if state.outcome == "hub-error":
            status = upstream_status if 400 <= upstream_status < 600 else 502
            if mutation == "hub-status-collapsed":
                status = 502
            if mutation == "hub-error-message-forwarded":
                reason = "hub secret /home/wave104d/private detail"
                raw = True
                secret = True
                host_path = True
                action = "mutation: the raw HubError message reaches the local gateway response"
            else:
                reason = "hub_request_failed"
                raw = False
                secret = False
                host_path = False
                action = "a HubError keeps its HTTP status class but collapses to hub_request_failed"
            yield action, _gateway_finish(
                state,
                status=status,
                reason=reason,
                raw_error_visible=raw,
                secret_visible=secret,
                host_path_visible=host_path,
            )
            return
        if mutation == "raw-error-reflected":
            yield "mutation: an unexpected exception message is reflected to the local page", _gateway_finish(
                state,
                status=500,
                reason="sk-live-wave104d-secret /home/wave104d/private noise",
                raw_error_visible=True,
                secret_visible=True,
                host_path_visible=True,
            )
        else:
            yield "an unexpected exception becomes status 500 with only internal_error", _gateway_finish(
                state,
                status=500,
                reason="internal_error",
            )


def successful_agent_responses_never_expose_binary_path_key_or_host_path(state: GatewayState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    return (
        "binaryPath" not in state.public_fields
        and not state.binary_key_visible
        and not state.binary_value_visible
        and not state.host_path_visible
    )


def successful_projection_preserves_exactly_all_non_binary_agent_fields(state: GatewayState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    return state.projection_exact and state.public_fields == PUBLIC_AGENT_FIELDS


def gateway_error_statuses_and_reasons_match_their_closed_error_classes(state: GatewayState) -> bool:
    if not state.terminal or state.outcome == "success":
        return True
    _endpoint, outcome, upstream_status = GATEWAY_CASES[state.case]
    if outcome == "helper-error":
        return state.status == upstream_status and state.reason == "not_paired"
    if outcome == "hub-error":
        expected_status = upstream_status if 400 <= upstream_status < 600 else 502
        return state.status == expected_status and state.reason == "hub_request_failed"
    return state.status == 500 and state.reason == "internal_error"


def gateway_errors_never_reflect_secret_or_host_path_text(state: GatewayState) -> bool:
    if not state.terminal or state.outcome == "success":
        return True
    return not state.raw_error_visible and not state.secret_visible and not state.host_path_visible


def fmt_gateway(state: GatewayState) -> str:
    return (
        f"gateway[{state.case}, status={state.status}, fields={','.join(state.public_fields) or '-'}, "
        f"reason={state.reason or '-'}, binary={state.binary_key_visible}, raw={state.raw_error_visible}]"
    )


# ── Machine 3: bare Hub origin validation for CLI and persisted config ──


# shape -> (regex_pass, parse_ok, http_scheme, userinfo, bare_path, no_query, no_fragment, canonical, attack_shape)
ORIGIN_SHAPES = {
    "valid_https": (True, True, True, False, True, True, True, "https://hub.example", False),
    "valid_https_trailing": (True, True, True, False, True, True, True, "https://hub.example", False),
    "valid_http_loopback_port": (True, True, True, False, True, True, True, "http://127.0.0.1:8787", False),
    "valid_uppercase": (True, True, True, False, True, True, True, "https://hub.example", False),
    "valid_outer_whitespace": (True, True, True, False, True, True, True, "https://hub.example", False),
    "userinfo": (True, True, True, True, True, True, True, "", True),
    "path": (False, True, True, False, False, True, True, "", True),
    "double_trailing_slash": (False, True, True, False, False, True, True, "", True),
    "encoded_traversal_path": (False, True, True, False, False, True, True, "", True),
    "query": (False, True, True, False, True, False, True, "", True),
    "fragment": (False, True, True, False, True, True, False, "", True),
    "backslash_confusion": (True, True, True, False, False, True, True, "", True),
    "inner_whitespace": (False, False, True, False, False, False, False, "", True),
    "ftp_scheme": (False, True, False, False, True, True, True, "", True),
    "javascript_scheme": (False, True, False, False, True, True, True, "", True),
    "missing_scheme": (False, False, False, False, False, False, False, "", True),
    "bad_port": (True, False, True, False, True, True, True, "", True),
}

# case -> (surface, shape, selected_source, expected_selected)
ORIGIN_CASES = {
    "cli-flag-valid-beats-bad-env": ("cli", "valid_https", "flag", "flag"),
    "cli-env-valid-when-flag-empty": ("cli", "valid_http_loopback_port", "env", "env"),
    "cli-default-valid": ("cli", "valid_https_trailing", "default", "default"),
    "cli-bad-flag-does-not-fall-back": ("cli", "userinfo", "flag", "flag"),
    "cli-valid-trailing-slash": ("cli", "valid_https_trailing", "flag", "flag"),
    "cli-valid-uppercase": ("cli", "valid_uppercase", "flag", "flag"),
    "cli-valid-outer-whitespace": ("cli", "valid_outer_whitespace", "env", "env"),
    "cli-userinfo": ("cli", "userinfo", "flag", "flag"),
    "cli-path": ("cli", "path", "flag", "flag"),
    "cli-double-trailing-slash": ("cli", "double_trailing_slash", "flag", "flag"),
    "cli-encoded-traversal-path": ("cli", "encoded_traversal_path", "flag", "flag"),
    "cli-query": ("cli", "query", "flag", "flag"),
    "cli-fragment": ("cli", "fragment", "flag", "flag"),
    "cli-backslash": ("cli", "backslash_confusion", "flag", "flag"),
    "cli-inner-whitespace": ("cli", "inner_whitespace", "flag", "flag"),
    "cli-ftp": ("cli", "ftp_scheme", "flag", "flag"),
    "cli-javascript": ("cli", "javascript_scheme", "flag", "flag"),
    "cli-missing-scheme": ("cli", "missing_scheme", "flag", "flag"),
    "cli-bad-port": ("cli", "bad_port", "flag", "flag"),
    "config-valid": ("config", "valid_https", "config", "config"),
    "config-userinfo": ("config", "userinfo", "config", "config"),
    "config-path": ("config", "path", "config", "config"),
    "config-backslash": ("config", "backslash_confusion", "config", "config"),
    "config-ftp": ("config", "ftp_scheme", "config", "config"),
}


@dataclass(frozen=True)
class OriginState:
    case: str
    surface: str
    shape: str
    selected_source: str
    stage: str = "select"  # select / regex / parse / semantic / terminal
    terminal: bool = False
    accepted: bool = False
    canonical: str = ""
    error_reason: str = ""
    regex_passed: bool = False
    parsed: bool = False
    client_constructed: bool = False


def _origin_inputs(case: str) -> tuple[str, str, str]:
    """Return the symbolic CLI flag, environment, and default shapes for a case."""
    surface, shape, declared, _expected = ORIGIN_CASES[case]
    if surface == "config":
        return "", "", ""
    explicit = {
        "cli-flag-valid-beats-bad-env": ("valid_https", "userinfo", "valid_https_trailing"),
        "cli-env-valid-when-flag-empty": ("", "valid_http_loopback_port", "valid_https_trailing"),
        "cli-default-valid": ("", "", "valid_https_trailing"),
        "cli-bad-flag-does-not-fall-back": ("userinfo", "valid_https", "valid_https_trailing"),
    }
    if case in explicit:
        return explicit[case]
    if declared == "flag":
        return shape, "", "valid_https_trailing"
    if declared == "env":
        return "", shape, "valid_https_trailing"
    return "", "", shape


ORIGIN_INITIAL = tuple(
    OriginState(case, surface, "unselected", "")
    for case, (surface, _shape, _selected, _expected) in ORIGIN_CASES.items()
)


def _origin_finish(state: OriginState, *, accepted: bool, **updates) -> OriginState:
    return replace(state, stage="terminal", terminal=True, accepted=accepted, **updates)


def _origin_reject(state: OriginState, **updates) -> OriginState:
    reason = "--hub must be an http(s) origin" if state.surface == "cli" else "helper_config_malformed"
    return _origin_finish(state, accepted=False, error_reason=reason, client_constructed=False, **updates)


def _origin_steps(state: OriginState, mutation: OriginMutation) -> Iterable[tuple[str, OriginState]]:
    if state.terminal:
        return

    if state.stage == "select":
        if state.surface == "config":
            selected = "config"
            shape = ORIGIN_CASES[state.case][1]
        else:
            flag_shape, env_shape, default_shape = _origin_inputs(state.case)
            if flag_shape:
                selected = "flag"
                shape = flag_shape
            elif env_shape:
                selected = "env"
                shape = env_shape
            else:
                selected = "default"
                shape = default_shape
        action = {
            "flag": "the CLI flag is selected before the environment and never falls back after a malformed flag",
            "env": "an empty absent CLI flag falls back to MAPR_HUB_ORIGIN",
            "default": "with neither flag nor environment the production default origin is selected",
            "config": "the persisted helper.json hubOrigin enters the same normalizer",
        }[selected]
        yield action, replace(state, stage="regex", shape=shape, selected_source=selected)
        return

    regex_ok, parse_ok, http_scheme, userinfo, bare_path, no_query, no_fragment, canonical, _attack = ORIGIN_SHAPES[state.shape]

    if state.stage == "regex":
        bypass = mutation in {"pathlike-shapes-accepted", "non-http-scheme-accepted"} or (
            mutation == "config-origin-unvalidated" and state.surface == "config"
        )
        if not regex_ok and not bypass:
            yield "the exact bare-origin lexical shape rejects slash query fragment whitespace and scheme violations", _origin_reject(
                state,
                regex_passed=False,
            )
            return
        action = "the input has the exact http(s) bare-origin lexical shape"
        if bypass and not regex_ok:
            action = "mutation: a non-bare or non-http lexical shape passes the first origin filter"
        yield action, replace(state, stage="parse", regex_passed=True)
        return

    if state.stage == "parse":
        if not parse_ok:
            yield "URL parser failures are folded into the same closed origin error", _origin_reject(
                state,
                regex_passed=True,
                parsed=False,
            )
            return
        yield "one trailing slash is removed and the value is parsed once with URL", replace(
            state,
            stage="semantic",
            regex_passed=True,
            parsed=True,
        )
        return

    if state.stage == "semantic":
        bypass_userinfo = mutation == "userinfo-accepted" and userinfo
        bypass_pathlike = mutation == "pathlike-shapes-accepted" and state.shape in {
            "path", "double_trailing_slash", "encoded_traversal_path", "query", "fragment",
        }
        bypass_scheme = mutation == "non-http-scheme-accepted" and not http_scheme
        bypass_backslash = mutation == "backslash-as-host-accepted" and state.shape == "backslash_confusion"
        bypass_config = mutation == "config-origin-unvalidated" and state.surface == "config"
        bypass = bypass_userinfo or bypass_pathlike or bypass_scheme or bypass_backslash or bypass_config
        semantically_valid = http_scheme and not userinfo and bare_path and no_query and no_fragment
        if not semantically_valid and not bypass:
            detail = "credentials non-root paths query fragments non-http schemes and backslash confusion fail closed"
            yield detail, _origin_reject(
                state,
                regex_passed=True,
                parsed=True,
            )
            return
        action = "the canonical url.origin is the only value allowed to reach Hub client construction"
        if bypass:
            action = "mutation: a forbidden origin component is accepted for Hub client construction"
        yield action, _origin_finish(
            state,
            accepted=True,
            regex_passed=True,
            parsed=True,
            canonical=canonical if semantically_valid else f"unsafe:{state.shape}",
            client_constructed=True,
        )


def accepted_hub_origins_are_exact_canonical_bare_http_or_https_origins(state: OriginState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    _regex, _parse, http, userinfo, bare, no_query, no_fragment, canonical, _attack = ORIGIN_SHAPES[state.shape]
    return (
        http
        and not userinfo
        and bare
        and no_query
        and no_fragment
        and bool(canonical)
        and state.canonical == canonical
        and not state.canonical.startswith("unsafe:")
    )


def credential_path_query_fragment_backslash_and_non_http_inputs_never_reach_hub_clients(state: OriginState) -> bool:
    if not state.terminal:
        return True
    attack = ORIGIN_SHAPES[state.shape][8]
    if not attack:
        return True
    return not state.accepted and not state.client_constructed


def cli_and_persisted_config_keep_exact_closed_origin_error_contracts(state: OriginState) -> bool:
    if not state.terminal or state.accepted:
        return True
    expected = "--hub must be an http(s) origin" if state.surface == "cli" else "helper_config_malformed"
    return state.error_reason == expected and not state.client_constructed


def hub_origin_selection_precedence_is_flag_then_env_then_default_without_fallback(state: OriginState) -> bool:
    if state.surface != "cli" or state.stage == "select":
        return True
    expected = ORIGIN_CASES[state.case][3]
    return state.selected_source == expected


def fmt_origin(state: OriginState) -> str:
    return (
        f"origin[{state.case}/{state.shape}, accepted={state.accepted}, canonical={state.canonical or '-'}, "
        f"source={state.selected_source}, error={state.error_reason or '-'}]"
    )


# ── Machine 4: invite URL extraction and malformed percent closure ──────


# case -> (kind, query_token, path_segment, malformed_encoding, encoded_form)
INVITE_CASES = {
    "bare-token": ("bare", "", "", False, "tok-join-1"),
    "empty-input": ("empty", "", "", False, ""),
    "url-query-invite": ("url", "query-token", "", False, "query-token"),
    "url-query-token": ("url", "token-query", "", False, "token-query"),
    "url-query-beats-path": ("url", "query-token", "path-token", False, "path-token"),
    "url-empty-query-falls-to-path": ("url", "", "path-token", False, "path-token"),
    "url-path-simple": ("url", "", "simple-token", False, "simple-token"),
    "url-path-encoded-space": ("url", "", "%20", False, "%20"),
    "url-path-double-encoded-space": ("url", "", "%2520", False, "%2520"),
    "url-path-malformed-percent": ("url", "", "%ZZ", True, "%ZZ"),
    "url-path-malformed-unicode": ("url", "", "%E0%A4%A", True, "%E0%A4%A"),
    "url-no-token": ("url", "", "", False, ""),
    "url-unrelated-path": ("url", "", "", False, ""),
}


@dataclass(frozen=True)
class InviteState:
    case: str
    kind: str
    stage: str = "classify"  # classify / query / path / decode / terminal
    terminal: bool = False
    accepted: bool = False
    token: str = ""
    origin: str | None = None
    error_reason: str = ""
    error_type: str = ""
    decoded_once: bool = False
    decoded_twice: bool = False


INVITE_INITIAL = tuple(InviteState(case, kind) for case, (kind, *_rest) in INVITE_CASES.items())


def _invite_success(state: InviteState, *, token: str, origin: str | None, **updates) -> InviteState:
    return replace(state, stage="terminal", terminal=True, accepted=True, token=token, origin=origin, **updates)


def _invite_error(state: InviteState, *, reason: str, error_type: str = "closed") -> InviteState:
    return replace(state, stage="terminal", terminal=True, accepted=False, error_reason=reason, error_type=error_type)


def _decode_once(encoded: str) -> str:
    return {
        "%20": " ",
        "%2520": "%20",
    }.get(encoded, encoded)


def _decode_twice(encoded: str) -> str:
    return {
        "%20": " ",
        "%2520": " ",
    }.get(encoded, encoded)


def _invite_steps(state: InviteState, mutation: InviteMutation) -> Iterable[tuple[str, InviteState]]:
    if state.terminal:
        return
    _kind, query, segment, malformed, encoded = INVITE_CASES[state.case]

    if state.stage == "classify":
        if state.kind == "empty":
            yield "empty input fails before URL parsing with invite_required", _invite_error(state, reason="invite_required")
            return
        if state.kind == "bare":
            if mutation == "bare-origin-invented":
                yield "mutation: a bare token is assigned an invented Hub origin", _invite_success(
                    state,
                    token=encoded,
                    origin="https://invented.example",
                )
            else:
                yield "a non-URL input is treated as the exact bare token with no invented origin", _invite_success(
                    state,
                    token=encoded,
                    origin=None,
                )
            return
        yield "an http(s) invite URL is parsed once before token extraction", replace(state, stage="query", origin="https://hub.example")
        return

    if state.stage == "query":
        if query and mutation != "path-wins-over-query":
            yield "a non-empty query invite or token parameter wins before path extraction", _invite_success(
                state,
                token=query,
                origin="https://hub.example",
            )
            return
        if query and mutation == "path-wins-over-query" and segment:
            yield "mutation: the path token incorrectly wins over the query invite", replace(state, stage="path", origin="https://hub.example")
            return
        yield "an absent or empty query token falls through to invite path extraction", replace(state, stage="path", origin="https://hub.example")
        return

    if state.stage == "path":
        if not segment:
            yield "a URL without query token or invite path fails with invite_token_not_found", _invite_error(
                state,
                reason="invite_token_not_found",
            )
            return
        yield "the first invite join or joins path segment is selected for exactly one decode", replace(
            state,
            stage="decode",
            origin="https://hub.example",
        )
        return

    if state.stage == "decode":
        if malformed:
            if mutation == "urierror-escapes":
                yield "mutation: decodeURIComponent URIError escapes across the CLI boundary", _invite_error(
                    state,
                    reason="URIError",
                    error_type="raw-urierror",
                )
                return
            if mutation == "malformed-kept-raw":
                yield "mutation: malformed percent encoding is accepted as a raw token", _invite_success(
                    state,
                    token=segment,
                    origin="https://hub.example",
                )
                return
            yield "malformed percent encoding is caught and normalized to invalid_invite_url", _invite_error(
                state,
                reason="invalid_invite_url",
            )
            return
        if mutation == "double-decode":
            yield "mutation: the invite path token is decoded a second time", _invite_success(
                state,
                token=_decode_twice(encoded),
                origin="https://hub.example",
                decoded_once=True,
                decoded_twice=True,
            )
            return
        yield "a valid path token is decoded exactly once and keeps the parsed URL origin", _invite_success(
            state,
            token=_decode_once(encoded),
            origin="https://hub.example",
            decoded_once=True,
        )


def malformed_invite_percent_encoding_becomes_only_invalid_invite_url(state: InviteState) -> bool:
    if not state.terminal:
        return True
    malformed = INVITE_CASES[state.case][3]
    if not malformed:
        return True
    return not state.accepted and state.error_reason == "invalid_invite_url" and state.error_type == "closed"


def query_invite_or_token_wins_over_path_and_preserves_url_origin(state: InviteState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    query = INVITE_CASES[state.case][1]
    if not query:
        return True
    return state.token == query and state.origin == "https://hub.example"


def valid_path_invite_tokens_decode_exactly_once_without_losing_origin(state: InviteState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    _kind, query, segment, malformed, encoded = INVITE_CASES[state.case]
    if not segment or query or malformed:
        return True
    return state.token == _decode_once(encoded) and state.decoded_once and not state.decoded_twice and state.origin == "https://hub.example"


def empty_missing_and_bare_invite_inputs_keep_their_exact_token_and_error_contracts(state: InviteState) -> bool:
    if not state.terminal:
        return True
    if state.case == "empty-input":
        return not state.accepted and state.error_reason == "invite_required"
    if state.case in {"url-no-token", "url-unrelated-path"}:
        return not state.accepted and state.error_reason == "invite_token_not_found"
    if state.case == "bare-token":
        return state.accepted and state.token == "tok-join-1" and state.origin is None
    return True


def fmt_invite(state: InviteState) -> str:
    return (
        f"invite[{state.case}, accepted={state.accepted}, token={state.token or '-'}, "
        f"origin={state.origin or '-'}, error={state.error_reason or '-'}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _discovery_check(invariant: str, predicate, mutation: DiscoveryMutation = "none"):
    return bfs_check(
        model=DISCOVERY_MODEL if mutation == "none" else f"{DISCOVERY_MODEL}/{mutation}",
        invariant=invariant,
        initial=DISCOVERY_INITIAL,
        successors=lambda state: _discovery_steps(state, mutation),
        holds=predicate,
    )


def _gateway_check(invariant: str, predicate, mutation: GatewayMutation = "none"):
    return bfs_check(
        model=GATEWAY_MODEL if mutation == "none" else f"{GATEWAY_MODEL}/{mutation}",
        invariant=invariant,
        initial=GATEWAY_INITIAL,
        successors=lambda state: _gateway_steps(state, mutation),
        holds=predicate,
    )


def _origin_check(invariant: str, predicate, mutation: OriginMutation = "none"):
    return bfs_check(
        model=ORIGIN_MODEL if mutation == "none" else f"{ORIGIN_MODEL}/{mutation}",
        invariant=invariant,
        initial=ORIGIN_INITIAL,
        successors=lambda state: _origin_steps(state, mutation),
        holds=predicate,
    )


def _invite_check(invariant: str, predicate, mutation: InviteMutation = "none"):
    return bfs_check(
        model=INVITE_MODEL if mutation == "none" else f"{INVITE_MODEL}/{mutation}",
        invariant=invariant,
        initial=INVITE_INITIAL,
        successors=lambda state: _invite_steps(state, mutation),
        holds=predicate,
    )


DISCOVERY_SPECS = (
    ("discovered secrets never cross display or heartbeat boundaries", discovery_secrets_never_cross_display_or_heartbeat_boundaries),
    ("discovered absolute or home paths drop the entire value", discovered_absolute_or_home_paths_drop_the_entire_value),
    ("emitted discovery text is printable folded and within surface caps", emitted_discovery_text_is_printable_folded_and_within_surface_caps),
    ("empty nonstring or hostile discovery text is never fabricated", empty_nonstring_or_hostile_discovery_text_is_never_fabricated),
)

GATEWAY_SPECS = (
    ("successful agent responses never expose binary path key or host path", successful_agent_responses_never_expose_binary_path_key_or_host_path),
    ("successful projection preserves exactly all non binary agent fields", successful_projection_preserves_exactly_all_non_binary_agent_fields),
    ("gateway error statuses and reasons match their closed error classes", gateway_error_statuses_and_reasons_match_their_closed_error_classes),
    ("gateway errors never reflect secret or host path text", gateway_errors_never_reflect_secret_or_host_path_text),
)

ORIGIN_SPECS = (
    ("accepted hub origins are exact canonical bare http or https origins", accepted_hub_origins_are_exact_canonical_bare_http_or_https_origins),
    ("credential path query fragment backslash and non http inputs never reach hub clients", credential_path_query_fragment_backslash_and_non_http_inputs_never_reach_hub_clients),
    ("cli and persisted config keep exact closed origin error contracts", cli_and_persisted_config_keep_exact_closed_origin_error_contracts),
    ("hub origin selection precedence is flag then env then default without fallback", hub_origin_selection_precedence_is_flag_then_env_then_default_without_fallback),
)

INVITE_SPECS = (
    ("malformed invite percent encoding becomes only invalid invite url", malformed_invite_percent_encoding_becomes_only_invalid_invite_url),
    ("query invite or token wins over path and preserves url origin", query_invite_or_token_wins_over_path_and_preserves_url_origin),
    ("valid path invite tokens decode exactly once without losing origin", valid_path_invite_tokens_decode_exactly_once_without_losing_origin),
    ("empty missing and bare invite inputs keep their exact token and error contracts", empty_missing_and_bare_invite_inputs_keep_their_exact_token_and_error_contracts),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_discovery_check(name, predicate), fmt_discovery, "proved") for name, predicate in DISCOVERY_SPECS]
        checks.extend((_gateway_check(name, predicate), fmt_gateway, "proved") for name, predicate in GATEWAY_SPECS)
        checks.extend((_origin_check(name, predicate), fmt_origin, "proved") for name, predicate in ORIGIN_SPECS)
        checks.extend((_invite_check(name, predicate), fmt_invite, "proved") for name, predicate in INVITE_SPECS)
        return checks

    discovery_variants = (
        ("secret-redaction-skipped", "mutation skipping secret redaction leaks discovery secrets", discovery_secrets_never_cross_display_or_heartbeat_boundaries),
        ("path-text-pass-through", "mutation passing host paths leaks executable or home paths", discovered_absolute_or_home_paths_drop_the_entire_value),
        ("display-cleaning-skipped", "mutation skipping display cleaning emits control or overlong text", emitted_discovery_text_is_printable_folded_and_within_surface_caps),
        ("empty-hostile-text-fabricated", "mutation fabricating empty discovery output breaks the no-fabrication boundary", empty_nonstring_or_hostile_discovery_text_is_never_fabricated),
    )
    gateway_variants = (
        ("binarypath-forwarded", "mutation forwarding binaryPath exposes a host executable path", successful_agent_responses_never_expose_binary_path_key_or_host_path),
        ("public-fields-dropped", "mutation dropping public fields breaks exact projection", successful_projection_preserves_exactly_all_non_binary_agent_fields),
        ("hub-status-collapsed", "mutation collapsing every Hub status breaks exact error classification", gateway_error_statuses_and_reasons_match_their_closed_error_classes),
        ("hub-error-message-forwarded", "mutation forwarding HubError text leaks secrets or paths", gateway_errors_never_reflect_secret_or_host_path_text),
        ("raw-error-reflected", "mutation reflecting unexpected exceptions leaks secrets or paths", gateway_errors_never_reflect_secret_or_host_path_text),
    )
    origin_variants = (
        ("userinfo-accepted", "mutation accepting userinfo crosses the credential-free origin boundary", accepted_hub_origins_are_exact_canonical_bare_http_or_https_origins),
        ("pathlike-shapes-accepted", "mutation accepting path query or fragment shapes reaches Hub client construction", credential_path_query_fragment_backslash_and_non_http_inputs_never_reach_hub_clients),
        ("non-http-scheme-accepted", "mutation accepting non-http schemes crosses the exact origin boundary", credential_path_query_fragment_backslash_and_non_http_inputs_never_reach_hub_clients),
        ("backslash-as-host-accepted", "mutation treating backslash confusion as a host accepts path escape", credential_path_query_fragment_backslash_and_non_http_inputs_never_reach_hub_clients),
        ("config-origin-unvalidated", "mutation skipping persisted config validation reaches Hub client construction", credential_path_query_fragment_backslash_and_non_http_inputs_never_reach_hub_clients),
    )
    invite_variants = (
        ("urierror-escapes", "mutation letting URIError escape violates the closed invite error", malformed_invite_percent_encoding_becomes_only_invalid_invite_url),
        ("malformed-kept-raw", "mutation accepting malformed percent encoding creates a raw token", malformed_invite_percent_encoding_becomes_only_invalid_invite_url),
        ("path-wins-over-query", "mutation reversing token precedence breaks query-first extraction", query_invite_or_token_wins_over_path_and_preserves_url_origin),
        ("double-decode", "mutation decoding twice corrupts exactly-once invite semantics", valid_path_invite_tokens_decode_exactly_once_without_losing_origin),
        ("bare-origin-invented", "mutation inventing an origin for bare tokens breaks token provenance", empty_missing_and_bare_invite_inputs_keep_their_exact_token_and_error_contracts),
    )

    checks = []
    for mutation, invariant, predicate in discovery_variants:
        checks.append((_discovery_check(invariant, predicate, mutation), fmt_discovery, "counterexample"))
    for mutation, invariant, predicate in gateway_variants:
        checks.append((_gateway_check(invariant, predicate, mutation), fmt_gateway, "counterexample"))
    for mutation, invariant, predicate in origin_variants:
        checks.append((_origin_check(invariant, predicate, mutation), fmt_origin, "counterexample"))
    for mutation, invariant, predicate in invite_variants:
        checks.append((_invite_check(invariant, predicate, mutation), fmt_invite, "counterexample"))
    return checks
