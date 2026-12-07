"""Model 43 — member engine/CLI trust boundaries and backend cursor/INT4/order bounds.

Grounding (real source at the Wave 100A base, origin/main after Wave 99A):

- ``workers/xmtp-member/src/engines/httpUrlPolicy.ts`` accepts only HTTPS URLs
  without userinfo, or plaintext HTTP URLs whose textual host is exactly
  ``127.0.0.1``, ``localhost``, or ``[::1]``.  The OpenAI-compatible, webhook,
  and legacy http-model paths in ``engines/httpEngines.ts`` and
  ``modelComplete.ts`` run that policy before the first fetch and pass
  ``redirect: "error"``.  ``engines/cliEngines.ts`` opens the Codex output file
  with ``O_NOFOLLOW`` when the platform exposes it, requires an ``fstat`` regular
  file, and maps output-open/read failure to ``cli_output_missing``.  Claude,
  Codex, Gemini, and generic CLI engines reject ``result.truncated`` instead of
  publishing a partial answer.
- ``workers/xmtp-member/src/helper/probeChildEnv.ts`` constructs probe child
  environments from a fixed POSIX or Windows whitelist plus the caller-supplied
  search PATH.  ``helper/knownAgents.ts`` and ``helper/discoverAssistants.ts``
  both route probe spawns through it rather than passing ``process.env``.
  ``cliCommands.ts`` normalizes owner-console ports before any fetch and routes
  all five owner API calls through one bounded 2 second ``hubRequestInit`` plus
  ``readJsonResponseBounded`` path.  ``cli.ts`` only forwards snake-case
  structured error reasons; ``helper/up.ts`` uses fixed helper-configuration
  error codes for unsafe permissions and malformed shapes.
- ``backend/app/api/rooms.py`` rejects malformed, naive, NUL-carrying, and
  over-long room cursor components before SQL and normalizes aware cursor
  timestamps to UTC.  ``backend/app/a2a/routes.py`` and
  ``backend/app/a2a/http_protocol.py`` enforce the signed PostgreSQL INT4
  boundary for event cursors.  ``backend/app/activity/schemas.py`` applies the
  same boundary to stream and checkpoint sequence/count fields.
  ``backend/app/api/search.py`` uses a window count for the page query and a
  COUNT fallback only for an empty deep page.  ``backend/app/approval/service.py``
  orders approvals by ``created_at DESC, id DESC``.

Finite scope and honesty boundary: JavaScript URL parsing is represented by the
same scheme, credential, host, and exact loopback-text rules for a fixture set
chosen at each boundary; the model does not reimplement every WHATWG URL corner
case.  Symlink behavior is the macOS/Linux open/fstat boundary that the anchored
code requests with ``O_NOFOLLOW``; native Windows never reaches this read because
the Codex engine constructor requires the platform sandbox and ``findBwrap`` is
false outside Linux.  Database behavior is represented by finite committed row
sets and exact integer/page arithmetic.  The search machine
exhaustively covers total row counts 0..5, offsets 0..7, and limits 1..3; this
crosses empty, partial, exact-boundary, and deep-page cases but is not a proof
about unbounded table sizes.  Approval pagination is proved for a fixed finite
row set because offset pagination cannot be stable under concurrent insertion
without a cursor or snapshot; the proved property is deterministic ordering and
complete coverage of that stable set, not isolation from concurrent writes.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from itertools import permutations, product
from typing import Literal
from urllib.parse import urlsplit

from modelcheck import bfs_check

EngineMutation = Literal[
    "none",
    "allow-public-http",
    "accept-url-credentials",
    "redirect-error-removed",
    "follow-symlink",
    "regular-file-check-removed",
    "truncation-accepted",
]
CliMutation = Literal[
    "none",
    "probe-env-passthrough",
    "owner-invalid-port-accepted",
    "owner-timeout-redirect-removed",
    "owner-json-unbounded",
    "cli-raw-error-exposed",
    "join-up-raw-detail-exposed",
]
BackendMutation = Literal[
    "none",
    "accept-naive-room-cursor",
    "remove-int4-upper-bound",
    "search-deep-count-fallback-removed",
    "approval-id-tiebreak-removed",
    "after-seq-negative-accepted",
    "stream-seq-upper-removed",
]

ENGINE_MODEL = "member-engine-http-url-symlink-and-truncation-bounds"
CLI_MODEL = "member-cli-probe-env-owner-port-and-closed-errors"
BACKEND_MODEL = "backend-pg-int4-utc-cursor-search-window-and-approval-order"

MAX_POSTGRES_INTEGER = 2**31 - 1
HUB_RESPONSE_MAX_BYTES = 1024 * 1024
OWNER_API_TIMEOUT_MS = 2_000


# ── Machine 1: HTTP URL policy, redirect boundary, symlink guard, truncation ──


@dataclass(frozen=True)
class UrlFixture:
    raw: str
    expected: bool
    category: str


URL_FIXTURES = {
    "valid-public-https": UrlFixture("https://api.example.com/v1", True, "public-https"),
    "valid-loopback-http-ip": UrlFixture("http://127.0.0.1:11434/v1", True, "loopback-http"),
    "valid-loopback-localhost": UrlFixture("http://localhost:3000/v1", True, "loopback-http"),
    "valid-loopback-ipv6": UrlFixture("http://[::1]:5000/v1", True, "loopback-http"),
    "public-cleartext-http": UrlFixture("http://api.example.com/v1", False, "public-http"),
    "loopback-looking-hostname": UrlFixture("http://127.0.0.1.evil.com/v1", False, "non-loopback-host"),
    "credentialed-https": UrlFixture("https://key@api.example.com/v1", False, "credentialed"),
    "credentialed-loopback": UrlFixture("http://user:pass@127.0.0.1:11434/v1", False, "credentialed"),
    "non-http-scheme": UrlFixture("ftp://127.0.0.1/file", False, "bad-scheme"),
    "non-loopback-ip": UrlFixture("http://192.168.1.20:8000/v1", False, "non-loopback-ip"),
    "empty-url": UrlFixture("", False, "malformed"),
}


_LOOPBACK_HTTP_RE = re.compile(r"^http:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)", re.IGNORECASE)


def _url_policy_allows(raw_url: str, mutation: EngineMutation = "none") -> bool:
    trimmed = raw_url.strip()
    if not trimmed:
        return False
    try:
        parsed = urlsplit(trimmed)
        hostname = parsed.hostname
        username = parsed.username
        password = parsed.password
    except ValueError:
        return False
    if not hostname:
        return False
    credentialed = bool(username or password)
    if credentialed and mutation != "accept-url-credentials":
        return False
    if parsed.scheme == "https":
        return trimmed.lower().startswith("https://")
    if parsed.scheme == "http":
        if mutation == "allow-public-http":
            return True
        return _LOOPBACK_HTTP_RE.match(trimmed) is not None
    return False


@dataclass(frozen=True)
class UrlState:
    scenario: str
    terminal: bool = False
    accepted: bool = False


def _url_steps(state: UrlState, mutation: EngineMutation):
    if state.terminal:
        return []
    fixture = URL_FIXTURES[state.scenario]
    accepted = _url_policy_allows(fixture.raw, mutation)
    action = "evaluate the outbound URL policy before any network use"
    if mutation == "allow-public-http" and fixture.category == "public-http":
        action = "mutation: allow public cleartext HTTP through the URL policy"
    elif mutation == "accept-url-credentials" and fixture.category == "credentialed":
        action = "mutation: accept a URL carrying userinfo credentials"
    return [(action, replace(state, terminal=True, accepted=accepted))]


@dataclass(frozen=True)
class HttpEngineFixture:
    engine: str  # openai-compatible / webhook / legacy-http-model
    url: str


HTTP_ENGINE_FIXTURES = {
    "openai-valid-https": HttpEngineFixture("openai-compatible", "https://api.example.com"),
    "webhook-valid-loopback": HttpEngineFixture("webhook", "http://127.0.0.1:8787/hook"),
    "legacy-valid-https": HttpEngineFixture("legacy-http-model", "https://model.example.com/complete"),
    "openai-public-http": HttpEngineFixture("openai-compatible", "http://api.example.com"),
    "webhook-credentialed": HttpEngineFixture("webhook", "https://secret@hook.example.com/hook"),
    "legacy-nonloopback-http": HttpEngineFixture("legacy-http-model", "http://192.168.1.20:8000/complete"),
}


@dataclass(frozen=True)
class HttpEngineState:
    scenario: str
    stage: str = "start"  # start / checked / fetch-sent / terminal
    policy_ran: bool = False
    policy_accepted: bool = False
    fetch_started: bool = False
    redirect_error: bool = False
    redirect_followed: bool = False
    redirect_target_received_secret_or_prompt: bool = False
    accepted_response: bool = False
    terminal: bool = False


def _http_engine_steps(state: HttpEngineState, mutation: EngineMutation):
    fixture = HTTP_ENGINE_FIXTURES[state.scenario]
    if state.terminal:
        return []
    if state.stage == "start":
        allowed = _url_policy_allows(fixture.url, mutation)
        action = f"{fixture.engine} runs isAllowedHttpsOrLoopbackHttpUrl before fetch"
        if not allowed:
            return [(action, replace(
                state,
                stage="terminal",
                policy_ran=True,
                policy_accepted=False,
                terminal=True,
            ))]
        return [(action, replace(state, stage="checked", policy_ran=True, policy_accepted=True))]
    if state.stage == "checked":
        redirect_error = mutation != "redirect-error-removed"
        action = f"{fixture.engine} sends the first request with redirect:error"
        if not redirect_error:
            action = f"mutation: {fixture.engine} sends the first request while allowing redirect following"
        return [(action, replace(
            state,
            stage="fetch-sent",
            fetch_started=True,
            redirect_error=redirect_error,
        ))]
    if state.stage == "fetch-sent":
        out = [(
            f"{fixture.engine} receives a direct in-policy response",
            replace(state, stage="terminal", terminal=True, accepted_response=True),
        )]
        if state.redirect_error:
            out.append((
                "the endpoint offers a redirect and fetch fails closed instead of following it",
                replace(
                    state,
                    stage="terminal",
                    terminal=True,
                    accepted_response=False,
                ),
            ))
        else:
            out.append((
                "mutation: the redirect is followed and the Authorization/signature/prompt leaves the allowed endpoint",
                replace(
                    state,
                    stage="terminal",
                    terminal=True,
                    redirect_followed=True,
                    redirect_target_received_secret_or_prompt=True,
                    accepted_response=True,
                ),
            ))
        return out


@dataclass(frozen=True)
class CodexOutputState:
    path_type: str  # regular-small / regular-large / symlink-secret / fifo / directory
    stage: str = "idle"  # idle / opened / terminal
    nofollow_used: bool = False
    stat_checked: bool = False
    host_target_read: bool = False
    accepted: bool = False
    failure_code: str = ""
    cleanup_done: bool = False
    terminal: bool = False


def _codex_output_fail(state: CodexOutputState) -> CodexOutputState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=False,
        failure_code="cli_output_missing",
        cleanup_done=True,
    )


def _codex_output_steps(state: CodexOutputState, mutation: EngineMutation):
    if state.terminal:
        return []
    if state.stage == "idle":
        follows_symlink = mutation == "follow-symlink"
        nofollow = not follows_symlink
        if state.path_type == "symlink-secret" and nofollow:
            return [(
                "O_NOFOLLOW makes opening the attacker-placed output symlink fail before any host target read",
                replace(_codex_output_fail(state), nofollow_used=True),
            )]
        action = "open the Codex output path with O_NOFOLLOW requested"
        if follows_symlink and state.path_type == "symlink-secret":
            action = "mutation: open the Codex output symlink without O_NOFOLLOW, following it to a host file"
        return [(action, replace(state, stage="opened", nofollow_used=nofollow))]
    if state.stage == "opened":
        regular = state.path_type in {"regular-small", "regular-large"} or (
            state.path_type == "symlink-secret" and mutation == "follow-symlink"
        )
        check_skipped = mutation == "regular-file-check-removed"
        if not check_skipped and not regular:
            return [(
                "fstat sees a non-regular output object and the engine fails closed",
                replace(_codex_output_fail(state), stat_checked=True),
            )]
        if state.path_type == "regular-large":
            return [(
                "the bounded output-file read crosses MAX_REPLY_BYTES and is rejected",
                replace(_codex_output_fail(state), stat_checked=not check_skipped),
            )]
        host_target = state.path_type == "symlink-secret"
        action = "a small regular Codex output file is accepted after open and fstat"
        if host_target:
            action = "mutation: the followed symlink exposes the host target as Codex output"
        elif state.path_type in {"fifo", "directory"}:
            action = "mutation: a non-regular output object is treated as readable reply bytes"
        return [(action, replace(
            state,
            stage="terminal",
            terminal=True,
            stat_checked=not check_skipped,
            host_target_read=host_target,
            accepted=True,
            cleanup_done=True,
        ))]
    return []


@dataclass(frozen=True)
class CliTruncationState:
    engine: str  # claude-code / codex / gemini-cli / cli-agent
    truncated: bool
    exit_code: int = 0
    stage: str = "completed"
    emitted_reply: bool = False
    failure_code: str = ""
    terminal: bool = False


def _cli_truncation_steps(state: CliTruncationState, mutation: EngineMutation):
    if state.terminal:
        return []
    if state.exit_code != 0:
        return [(
            f"{state.engine} preserves the earlier cli_exited failure instead of treating truncated output as data",
            replace(state, terminal=True, emitted_reply=False, failure_code="cli_exited"),
        )]
    accepts_truncated = mutation == "truncation-accepted"
    if state.truncated:
        if accepts_truncated:
            return [(
                f"mutation: {state.engine} publishes a truncated child-output fragment as the model answer",
                replace(state, terminal=True, emitted_reply=True),
            )]
        return [(
            f"{state.engine} sees result.truncated after a zero exit and fails closed with cli_output_missing",
            replace(state, terminal=True, emitted_reply=False, failure_code="cli_output_missing"),
        )]
    return [(
        f"{state.engine} accepts only an untruncated zero-exit completed result",
        replace(state, terminal=True, emitted_reply=True),
    )]


ENGINE_INITIAL = tuple(
    [UrlState(scenario) for scenario in URL_FIXTURES]
    + [HttpEngineState(scenario) for scenario in HTTP_ENGINE_FIXTURES]
    + [CodexOutputState(path_type) for path_type in (
        "regular-small", "regular-large", "symlink-secret", "fifo", "directory"
    )]
    + [CliTruncationState(engine, truncated, exit_code) for engine in (
        "claude-code", "codex", "gemini-cli", "cli-agent"
    ) for truncated in (False, True) for exit_code in (0, 2)]
)


def _engine_successors(state, mutation: EngineMutation):
    if isinstance(state, UrlState):
        return _url_steps(state, mutation)
    if isinstance(state, HttpEngineState):
        return _http_engine_steps(state, mutation)
    if isinstance(state, CodexOutputState):
        return _codex_output_steps(state, mutation)
    if isinstance(state, CliTruncationState):
        return _cli_truncation_steps(state, mutation)
    raise TypeError(state)


def url_policy_boundary_is_exact(state) -> bool:
    if not isinstance(state, UrlState) or not state.terminal:
        return True
    return state.accepted == URL_FIXTURES[state.scenario].expected


def denied_http_urls_never_reach_fetch(state) -> bool:
    if not isinstance(state, HttpEngineState):
        return True
    baseline_allowed = _url_policy_allows(HTTP_ENGINE_FIXTURES[state.scenario].url, "none")
    return baseline_allowed or not state.fetch_started


def http_engines_run_policy_before_first_fetch(state) -> bool:
    if not isinstance(state, HttpEngineState):
        return True
    return not state.fetch_started or state.policy_ran


def every_http_fetch_disables_redirect_following(state) -> bool:
    if not isinstance(state, HttpEngineState):
        return True
    return not state.fetch_started or state.redirect_error


def redirect_targets_never_receive_secret_or_prompt(state) -> bool:
    if not isinstance(state, HttpEngineState):
        return True
    return not state.redirect_target_received_secret_or_prompt


def codex_symlink_never_reads_host_target(state) -> bool:
    if not isinstance(state, CodexOutputState) or state.path_type != "symlink-secret" or not state.terminal:
        return True
    return not state.host_target_read and not state.accepted and state.nofollow_used


def codex_nonregular_output_is_never_accepted(state) -> bool:
    if not isinstance(state, CodexOutputState) or state.path_type not in {"fifo", "directory"} or not state.terminal:
        return True
    return not state.accepted


def codex_output_failures_close_with_missing_code_and_cleanup(state) -> bool:
    if not isinstance(state, CodexOutputState) or not state.terminal or state.accepted:
        return True
    return state.failure_code == "cli_output_missing" and state.cleanup_done


def claude_and_codex_truncation_never_becomes_reply(state) -> bool:
    if not isinstance(state, CliTruncationState) or state.engine not in {"claude-code", "codex"}:
        return True
    if not state.terminal or not state.truncated:
        return True
    expected_failure = "cli_exited" if state.exit_code != 0 else "cli_output_missing"
    return not state.emitted_reply and state.failure_code == expected_failure


def gemini_and_cli_agent_truncation_never_becomes_reply(state) -> bool:
    if not isinstance(state, CliTruncationState) or state.engine not in {"gemini-cli", "cli-agent"}:
        return True
    if not state.terminal or not state.truncated:
        return True
    expected_failure = "cli_exited" if state.exit_code != 0 else "cli_output_missing"
    return not state.emitted_reply and state.failure_code == expected_failure


def fmt_engine_state(state) -> str:
    if isinstance(state, UrlState):
        return f"url={state.scenario}, terminal={state.terminal}, accepted={state.accepted}"
    if isinstance(state, HttpEngineState):
        return (
            f"http={state.scenario}, stage={state.stage}, policy={state.policy_ran}/{state.policy_accepted}, "
            f"fetch={state.fetch_started}, redirect_error={state.redirect_error}, "
            f"redirect_leak={state.redirect_target_received_secret_or_prompt}"
        )
    if isinstance(state, CodexOutputState):
        return (
            f"codex-output={state.path_type}, stage={state.stage}, nofollow={state.nofollow_used}, "
            f"host_read={state.host_target_read}, accepted={state.accepted}, failure={state.failure_code}"
        )
    if isinstance(state, CliTruncationState):
        return (
            f"cli={state.engine}, truncated={state.truncated}, emitted={state.emitted_reply}, "
            f"failure={state.failure_code}, terminal={state.terminal}"
        )
    return repr(state)


def _engine_check(invariant: str, predicate, mutation: EngineMutation = "none"):
    return bfs_check(
        model=ENGINE_MODEL,
        invariant=invariant,
        initial=ENGINE_INITIAL,
        successors=lambda state: _engine_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 2: probe env, owner-console port/network bounds, closed CLI errors ──


POSIX_PROBE_KEYS = frozenset({"HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR"})
WINDOWS_PROBE_KEYS = frozenset({
    "SystemRoot", "windir", "ComSpec", "PATHEXT", "USERPROFILE",
    "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
})
SECRET_PROBE_KEYS = frozenset({
    "XMTP_WALLET_KEY", "HUB_TOKEN", "MAPR_HELPER_SECRET",
    "AWS_SECRET_ACCESS_KEY", "OPENAI_API_KEY", "UNKNOWN_API_KEY",
})
POSIX_HOST_KEYS = frozenset(
    {"PATH", "TERM"} | POSIX_PROBE_KEYS | SECRET_PROBE_KEYS
)
WINDOWS_HOST_KEYS = frozenset(
    {"PATH", "Path"} | WINDOWS_PROBE_KEYS | SECRET_PROBE_KEYS
)


@dataclass(frozen=True)
class ProbeEnvState:
    caller: str  # knownAgents-readVersion / knownAgents-runLines / discoverAssistants
    platform: str  # posix / win32
    stage: str = "start"  # start / built / spawned / terminal
    used_probe_child_env: bool = False
    child_keys: tuple[str, ...] = ()
    child_path_from_search: bool = False
    terminal: bool = False


PROBE_INITIAL_PARTS = []
for _caller in ("knownAgents-readVersion", "knownAgents-runLines", "discoverAssistants"):
    for _platform in ("posix", "win32"):
        PROBE_INITIAL_PARTS.append(ProbeEnvState(_caller, _platform))
PROBE_INITIAL = tuple(PROBE_INITIAL_PARTS)


def _probe_steps(state: ProbeEnvState, mutation: CliMutation):
    if state.terminal:
        return []
    if state.stage == "start":
        host_keys = WINDOWS_HOST_KEYS if state.platform == "win32" else POSIX_HOST_KEYS
        whitelist = WINDOWS_PROBE_KEYS if state.platform == "win32" else POSIX_PROBE_KEYS
        if mutation == "probe-env-passthrough":
            child_keys = tuple(sorted(host_keys))
            return [(
                f"mutation: {state.caller} passes the whole process environment into a {state.platform} probe child",
                replace(
                    state,
                    stage="built",
                    used_probe_child_env=False,
                    child_keys=child_keys,
                    child_path_from_search=False,
                ),
            )]
        child_keys = tuple(sorted({"PATH"} | (whitelist & host_keys)))
        return [(
            f"{state.caller} builds a whitelist-only {state.platform} probe environment through probeChildEnv",
            replace(
                state,
                stage="built",
                used_probe_child_env=True,
                child_keys=child_keys,
                child_path_from_search=True,
            ),
        )]
    if state.stage == "built":
        return [(
            f"{state.caller} spawns the read-only probe without a shell",
            replace(state, stage="terminal", terminal=True),
        )]
    return []


OWNER_ENDPOINTS = {
    "request": ("POST", "/api/requests"),
    "consents": ("GET", "/api/state"),
    "approve": ("POST", "/api/consents/example/approve"),
    "deny": ("POST", "/api/consents/example/deny"),
    "task": ("POST", "/api/tasks"),
}


@dataclass(frozen=True)
class OwnerApiState:
    endpoint: str
    port: str
    response_bytes: int = 32
    stage: str = "idle"  # idle / validated / fetched / terminal
    normalized_port: str = ""
    validation_error: str = ""
    fetch_started: bool = False
    fetch_host: str = ""
    fetch_path: str = ""
    fetch_method: str = ""
    timeout_ms: int | None = None
    redirect_error: bool = False
    read_started: bool = False
    max_bytes: int | None = None
    oversize_rejected: bool = False
    accepted_response: bool = False
    terminal: bool = False


def _normalize_owner_port(port: str, mutation: CliMutation = "none") -> str | None:
    if mutation == "owner-invalid-port-accepted":
        return port.strip() or port
    if re.fullmatch(r"\d{1,5}", port) is None:
        return None
    value = int(port)
    if not 1 <= value <= 65535:
        return None
    return str(value)


def _owner_api_steps(state: OwnerApiState, mutation: CliMutation):
    if state.terminal:
        return []
    method, pathname = OWNER_ENDPOINTS[state.endpoint]
    if state.stage == "idle":
        normalized = _normalize_owner_port(state.port, mutation)
        if normalized is None:
            return [(
                "normalizeOwnerApiPort rejects malformed, injected, or out-of-range input before any fetch",
                replace(state, stage="terminal", validation_error="invalid_owner_port", terminal=True),
            )]
        action = "normalizeOwnerApiPort accepts a decimal port in 1..65535 and canonicalizes it"
        if _normalize_owner_port(state.port, "none") is None:
            action = "mutation: an invalid owner port is accepted and used to build the loopback URL"
        return [(action, replace(state, stage="validated", normalized_port=normalized))]
    if state.stage == "validated":
        timeout = None if mutation == "owner-timeout-redirect-removed" else OWNER_API_TIMEOUT_MS
        redirect_error = mutation != "owner-timeout-redirect-removed"
        action = "ownerApiJson fetches 127.0.0.1 through hubRequestInit with a two-second timeout and redirect:error"
        if mutation == "owner-timeout-redirect-removed":
            action = "mutation: ownerApiJson fetches without its two-second timeout and allows redirects"
        return [(action, replace(
            state,
            stage="fetched",
            fetch_started=True,
            fetch_host="127.0.0.1",
            fetch_path=pathname,
            fetch_method=method,
            timeout_ms=timeout,
            redirect_error=redirect_error,
        ))]
    if state.stage == "fetched":
        max_bytes = None if mutation == "owner-json-unbounded" else HUB_RESPONSE_MAX_BYTES
        oversize = state.response_bytes > HUB_RESPONSE_MAX_BYTES
        accepted = max_bytes is None or not oversize
        action = "readJsonResponseBounded parses the owner response inside the one-megabyte cap"
        if mutation == "owner-json-unbounded" and oversize:
            action = "mutation: an oversize owner response is read and parsed without the byte cap"
        return [(action, replace(
            state,
            stage="terminal",
            terminal=True,
            read_started=True,
            max_bytes=max_bytes,
            oversize_rejected=oversize and not accepted,
            accepted_response=accepted,
        ))]
    return []


OWNER_VALID_PORTS = ("1", "80", "00080", "8787", "65535")
OWNER_INVALID_PORTS = ("", "0", "65536", "99999", "-1", " 8787", "8787;evil", "8787/path", "0x123")


def _owner_initial() -> tuple[OwnerApiState, ...]:
    states = [OwnerApiState(endpoint, "8787") for endpoint in OWNER_ENDPOINTS]
    states.extend(OwnerApiState("request", port) for port in OWNER_VALID_PORTS)
    states.extend(OwnerApiState("consents", port) for port in OWNER_INVALID_PORTS)
    states.append(OwnerApiState("approve", "8787", response_bytes=HUB_RESPONSE_MAX_BYTES + 1))
    return tuple(states)


OWNER_INITIAL = _owner_initial()


_SAFE_CLI_REASON_RE = re.compile(r"^[a-z][a-z0-9_]*(?::\d+)?$")
UNSAFE_PATH_ERROR = "ENOENT: no such file or directory, open '/home/alice/.mapr/helper.json'"
UNSAFE_SECRET_ERROR = "upstream failed with secret token abc123"


@dataclass(frozen=True)
class SafeCliFixture:
    raw: str
    classification: str  # safe / private-path / secret


SAFE_CLI_FIXTURES = {
    "invalid-owner-port": SafeCliFixture("invalid_owner_port", "safe"),
    "nonce-http-status": SafeCliFixture("nonce_failed:429", "safe"),
    "unsafe-permissions": SafeCliFixture("helper_config_unsafe_permissions", "safe"),
    "malformed-config": SafeCliFixture("helper_config_malformed", "safe"),
    "private-path-error": SafeCliFixture(UNSAFE_PATH_ERROR, "private-path"),
    "secret-error": SafeCliFixture(UNSAFE_SECRET_ERROR, "secret"),
}


@dataclass(frozen=True)
class SafeCliState:
    scenario: str
    mode: str  # json / join-human
    stage: str = "thrown"
    output_reason: str = ""
    output_text: str = ""
    unsafe_echoed: bool = False
    terminal: bool = False


def _baseline_safe_reason(raw: str) -> str:
    return raw if _SAFE_CLI_REASON_RE.fullmatch(raw) else "command_failed"


def _unsafe_output(text: str) -> bool:
    return "/home/" in text or "secret token" in text or "ENOENT" in text


def _safe_cli_steps(state: SafeCliState, mutation: CliMutation):
    if state.terminal:
        return []
    fixture = SAFE_CLI_FIXTURES[state.scenario]
    raw = fixture.raw
    if mutation == "cli-raw-error-exposed":
        safe_reason = raw
    else:
        safe_reason = _baseline_safe_reason(raw)
    if state.mode == "json":
        output = json.dumps({"ok": False, "reason": safe_reason}, separators=(",", ":"))
        action = "the CLI catch boundary emits only the safe structured reason in JSON mode"
        if mutation == "cli-raw-error-exposed" and safe_reason != _baseline_safe_reason(raw):
            action = "mutation: JSON mode echoes the raw exception text"
        return [(action, replace(
            state,
            terminal=True,
            output_reason=safe_reason,
            output_text=output,
            unsafe_echoed=_unsafe_output(output),
        ))]
    detail = raw if safe_reason != "command_failed" else ""
    if mutation == "join-up-raw-detail-exposed":
        detail = raw
    classified = "registration_failed"
    if raw in {"invite_required", "invite_token_not_found", "invalid_invite_url"}:
        classified = raw
    output = f"{classified}\n细节：{detail}" if detail else classified
    action = "join human mode classifies the failure and includes detail only when safeCliReason kept it"
    if mutation == "join-up-raw-detail-exposed" and detail != (raw if _baseline_safe_reason(raw) != "command_failed" else ""):
        action = "mutation: join human mode echoes the raw exception detail"
    return [(action, replace(
        state,
        terminal=True,
        output_reason=safe_reason,
        output_text=output,
        unsafe_echoed=_unsafe_output(output),
    ))]


SAFE_CLI_INITIAL = tuple(
    SafeCliState(scenario, mode)
    for scenario in SAFE_CLI_FIXTURES
    for mode in ("json", "join-human")
)


@dataclass(frozen=True)
class UpConfigState:
    scenario: str  # valid / unsafe-permissions / malformed-shape
    stage: str = "idle"
    accepted: bool = False
    failure_code: str = ""
    thrown_text: str = ""
    terminal: bool = False


def _up_config_steps(state: UpConfigState, mutation: CliMutation):
    if state.terminal:
        return []
    raw_path_error = "Error while reading /home/alice/.mapr/helper.json"
    if state.scenario == "valid":
        return [(
            "helper.json passes the 0600 file boundary and required shape checks",
            replace(state, terminal=True, accepted=True),
        )]
    expected = "helper_config_unsafe_permissions" if state.scenario == "unsafe-permissions" else "helper_config_malformed"
    if mutation == "join-up-raw-detail-exposed":
        return [(
            "mutation: up.ts throws a raw filesystem/config error containing the private config path",
            replace(state, terminal=True, failure_code="raw-path-error", thrown_text=raw_path_error),
        )]
    return [(
        f"up.ts fails closed with the fixed {expected} code and no filesystem path",
        replace(state, terminal=True, failure_code=expected, thrown_text=expected),
    )]


UP_CONFIG_INITIAL = tuple(
    UpConfigState(scenario) for scenario in ("valid", "unsafe-permissions", "malformed-shape")
)


CLI_INITIAL = PROBE_INITIAL + OWNER_INITIAL + SAFE_CLI_INITIAL + UP_CONFIG_INITIAL


def _cli_successors(state, mutation: CliMutation):
    if isinstance(state, ProbeEnvState):
        return _probe_steps(state, mutation)
    if isinstance(state, OwnerApiState):
        return _owner_api_steps(state, mutation)
    if isinstance(state, SafeCliState):
        return _safe_cli_steps(state, mutation)
    if isinstance(state, UpConfigState):
        return _up_config_steps(state, mutation)
    raise TypeError(state)


def posix_probe_environment_is_exact_and_secret_free(state) -> bool:
    if not isinstance(state, ProbeEnvState) or state.platform != "posix" or not state.terminal:
        return True
    expected = tuple(sorted({"PATH"} | (POSIX_PROBE_KEYS & POSIX_HOST_KEYS)))
    return (
        state.child_keys == expected
        and not SECRET_PROBE_KEYS.intersection(state.child_keys)
        and state.child_path_from_search
    )


def windows_probe_environment_is_exact_and_secret_free(state) -> bool:
    if not isinstance(state, ProbeEnvState) or state.platform != "win32" or not state.terminal:
        return True
    expected = tuple(sorted({"PATH"} | (WINDOWS_PROBE_KEYS & WINDOWS_HOST_KEYS)))
    return (
        state.child_keys == expected
        and not SECRET_PROBE_KEYS.intersection(state.child_keys)
        and state.child_path_from_search
    )


def known_agents_probes_use_probe_child_env(state) -> bool:
    if not isinstance(state, ProbeEnvState) or not state.caller.startswith("knownAgents") or not state.terminal:
        return True
    return state.used_probe_child_env


def discovery_probes_use_probe_child_env(state) -> bool:
    if not isinstance(state, ProbeEnvState) or state.caller != "discoverAssistants" or not state.terminal:
        return True
    return state.used_probe_child_env


def owner_port_normalization_is_exact(state) -> bool:
    if not isinstance(state, OwnerApiState) or not state.terminal:
        return True
    expected = _normalize_owner_port(state.port, "none")
    if expected is None:
        return state.validation_error == "invalid_owner_port" and not state.normalized_port
    return not state.validation_error and state.normalized_port == expected


def invalid_owner_ports_never_reach_fetch(state) -> bool:
    if not isinstance(state, OwnerApiState):
        return True
    if _normalize_owner_port(state.port, "none") is not None:
        return True
    return not state.fetch_started


def owner_requests_use_loopback_timeout_and_no_redirects(state) -> bool:
    if not isinstance(state, OwnerApiState) or not state.fetch_started:
        return True
    method, pathname = OWNER_ENDPOINTS[state.endpoint]
    return (
        state.fetch_host == "127.0.0.1"
        and state.fetch_path == pathname
        and state.fetch_method == method
        and state.timeout_ms == OWNER_API_TIMEOUT_MS
        and state.redirect_error
    )


def owner_json_reads_are_bounded(state) -> bool:
    if not isinstance(state, OwnerApiState) or not state.read_started:
        return True
    if state.max_bytes != HUB_RESPONSE_MAX_BYTES:
        return False
    if state.response_bytes > HUB_RESPONSE_MAX_BYTES:
        return state.oversize_rejected and not state.accepted_response
    return True


def json_cli_errors_use_safe_reasons_without_private_paths(state) -> bool:
    if not isinstance(state, SafeCliState) or state.mode != "json" or not state.terminal:
        return True
    raw = SAFE_CLI_FIXTURES[state.scenario].raw
    return state.output_reason == _baseline_safe_reason(raw) and not state.unsafe_echoed


def join_human_and_up_errors_never_leak_raw_paths_or_secrets(state) -> bool:
    if isinstance(state, SafeCliState):
        if state.mode != "join-human" or not state.terminal:
            return True
        raw = SAFE_CLI_FIXTURES[state.scenario].raw
        expected_detail = raw if _baseline_safe_reason(raw) != "command_failed" else ""
        if expected_detail:
            return expected_detail in state.output_text and not state.unsafe_echoed
        return raw not in state.output_text and not state.unsafe_echoed
    if isinstance(state, UpConfigState):
        if not state.terminal or state.scenario == "valid":
            return True
        expected = "helper_config_unsafe_permissions" if state.scenario == "unsafe-permissions" else "helper_config_malformed"
        return state.failure_code == expected and state.thrown_text == expected and not _unsafe_output(state.thrown_text)
    return True


def fmt_cli_state(state) -> str:
    if isinstance(state, ProbeEnvState):
        return (
            f"probe={state.caller}/{state.platform}, helper={state.used_probe_child_env}, "
            f"keys={','.join(state.child_keys) or 'none'}"
        )
    if isinstance(state, OwnerApiState):
        return (
            f"owner={state.endpoint}, port={state.port!r}->{state.normalized_port!r}, stage={state.stage}, "
            f"fetch={state.fetch_started}, timeout={state.timeout_ms}, max_bytes={state.max_bytes}"
        )
    if isinstance(state, SafeCliState):
        return f"cli-error={state.scenario}/{state.mode}, reason={state.output_reason}, unsafe={state.unsafe_echoed}"
    if isinstance(state, UpConfigState):
        return f"up-config={state.scenario}, accepted={state.accepted}, failure={state.failure_code}"
    return repr(state)


def _cli_check(invariant: str, predicate, mutation: CliMutation = "none"):
    return bfs_check(
        model=CLI_MODEL,
        invariant=invariant,
        initial=CLI_INITIAL,
        successors=lambda state: _cli_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 3: UTC room cursor, INT4 bounds, search window, approval ordering ──


def _encode_room_cursor(values) -> str:
    payload = json.dumps(values, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _room_cursor_fixture_values(scenario: str):
    base_time = "2025-01-01T12:00:00"
    fixtures = {
        "valid-utc": [base_time + "+00:00", "room-a"],
        "valid-positive-offset": [base_time + "+05:30", "room-a"],
        "valid-negative-offset": [base_time + "-07:00", "room-z"],
        "naive-cursor": [base_time, "room-a"],
        "nul-room-id": [base_time + "+00:00", "room\0id"],
        "overlong-room-id": [base_time + "+00:00", "x" * 37],
        "empty-room-id": [base_time + "+00:00", ""],
        "nonstring-room-id": [base_time + "+00:00", 7],
        "wrong-shape": {"created_at": base_time + "+00:00", "room_id": "room-a"},
        "wrong-length": [base_time + "+00:00"],
    }
    return fixtures.get(scenario)


ROOM_INVALID_SCENARIOS = frozenset({
    "malformed-base64", "wrong-shape", "wrong-length", "naive-cursor",
    "nul-room-id", "overlong-room-id", "empty-room-id", "nonstring-room-id",
})
ROOM_VALID_SCENARIOS = frozenset({"valid-utc", "valid-positive-offset", "valid-negative-offset"})
EXPECTED_ROOM_NORMALIZED = {
    "valid-utc": ("2025-01-01T12:00:00+00:00", "room-a"),
    "valid-positive-offset": ("2025-01-01T06:30:00+00:00", "room-a"),
    "valid-negative-offset": ("2025-01-01T19:00:00+00:00", "room-z"),
}


@dataclass(frozen=True)
class RoomCursorState:
    scenario: str
    raw_cursor: str | None
    stage: str = "idle"
    rejected: bool = False
    reached_sql: bool = False
    normalized_created_at: str = ""
    normalized_room_id: str = ""
    predicate_shape: tuple[str, ...] = ()
    terminal: bool = False


def _room_initial() -> tuple[RoomCursorState, ...]:
    states = []
    for scenario in sorted(ROOM_VALID_SCENARIOS | ROOM_INVALID_SCENARIOS | {"no-cursor"}):
        if scenario == "malformed-base64":
            raw = "!!not-base64!!"
        elif scenario == "no-cursor":
            raw = None
        else:
            raw = _encode_room_cursor(_room_cursor_fixture_values(scenario))
        states.append(RoomCursorState(scenario, raw))
    return tuple(states)


ROOM_INITIAL = _room_initial()


def _decode_room_cursor(raw: str, mutation: BackendMutation):
    payload = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
    values = json.loads(payload)
    if not isinstance(values, list) or len(values) != 2:
        raise ValueError("shape")
    created_raw, room_id = values
    if not isinstance(created_raw, str):
        raise ValueError("created-at")
    created = datetime.fromisoformat(created_raw)
    aware = created.tzinfo is not None and created.utcoffset() is not None
    if not aware and mutation != "accept-naive-room-cursor":
        raise ValueError("naive")
    normalized = created.astimezone(timezone.utc) if aware else created
    if not isinstance(room_id, str) or not 1 <= len(room_id) <= 36 or "\0" in room_id:
        raise ValueError("room-id")
    return normalized, room_id


def _room_cursor_steps(state: RoomCursorState, mutation: BackendMutation):
    if state.terminal:
        return []
    if state.raw_cursor is None:
        return [(
            "a missing room cursor compiles to the always-true first-page predicate",
            replace(
                state,
                terminal=True,
                reached_sql=True,
                predicate_shape=("true",),
            ),
        )]
    try:
        normalized, room_id = _decode_room_cursor(state.raw_cursor, mutation)
    except (TypeError, ValueError, json.JSONDecodeError):
        return [(
            "room_page_after rejects the malformed unsafe cursor before SQL execution",
            replace(state, terminal=True, rejected=True),
        )]
    action = "room_page_after validates the cursor, normalizes its aware timestamp to UTC, then compiles the strict composite predicate"
    if state.scenario == "naive-cursor" and mutation == "accept-naive-room-cursor":
        action = "mutation: room_page_after accepts a naive cursor and sends it toward SQL without UTC normalization"
    return [(action, replace(
        state,
        terminal=True,
        reached_sql=True,
        normalized_created_at=normalized.isoformat(),
        normalized_room_id=room_id,
        predicate_shape=("created_at < cursor", "OR", "created_at = cursor AND room_id > cursor_id"),
    ))]


INT_SURFACES = (
    "a2a-rest-events-after-seq",
    "a2a-stream-after-seq",
    "activity-stream-seq",
    "checkpoint-head-seq",
    "checkpoint-entry-count",
)
AFTER_SEQ_SURFACES = frozenset({"a2a-rest-events-after-seq", "a2a-stream-after-seq"})
INT_VALUES = (-1, 0, 1, MAX_POSTGRES_INTEGER, MAX_POSTGRES_INTEGER + 1)


@dataclass(frozen=True)
class IntBoundaryState:
    surface: str
    value: int
    stage: str = "idle"
    accepted: bool = False
    rejected: bool = False
    reached_postgres: bool = False
    terminal: bool = False


def _int_value_valid(surface: str, value: int, mutation: BackendMutation = "none") -> bool:
    if type(value) is not int:
        return False
    lower_ok = value >= 0
    if mutation == "after-seq-negative-accepted" and surface in AFTER_SEQ_SURFACES:
        lower_ok = True
    upper_ok = value <= MAX_POSTGRES_INTEGER
    if mutation == "remove-int4-upper-bound":
        upper_ok = True
    if mutation == "stream-seq-upper-removed" and surface == "activity-stream-seq":
        upper_ok = True
    return lower_ok and upper_ok


def _int_boundary_steps(state: IntBoundaryState, mutation: BackendMutation):
    if state.terminal:
        return []
    valid = _int_value_valid(state.surface, state.value, mutation)
    if valid:
        action = f"{state.surface} accepts the in-range integer and passes it to the parameterized database boundary"
        if not _int_value_valid(state.surface, state.value, "none"):
            action = f"mutation: {state.surface} accepts an out-of-range integer into the database boundary"
        return [(action, replace(state, terminal=True, accepted=True, reached_postgres=True))]
    return [(
        f"{state.surface} rejects the negative, boolean, or INT4-overrange input before PostgreSQL",
        replace(state, terminal=True, rejected=True),
    )]


INT_INITIAL = tuple(
    IntBoundaryState(surface, value)
    for surface in INT_SURFACES
    for value in INT_VALUES
)


@dataclass(frozen=True)
class SearchWindowState:
    row_ids: tuple[str, ...]
    offset: int
    limit: int
    stage: str = "idle"
    result_ids: tuple[str, ...] = ()
    total: int = -1
    query_count: int = 0
    fallback_used: bool = False
    terminal: bool = False


def _search_initial() -> tuple[SearchWindowState, ...]:
    states = []
    for total_rows in range(0, 6):
        row_ids = tuple(f"m{index}" for index in range(total_rows))
        for offset in range(0, 8):
            for limit in (1, 2, 3):
                states.append(SearchWindowState(row_ids, offset, limit))
    return tuple(states)


SEARCH_INITIAL = _search_initial()


def _search_steps(state: SearchWindowState, mutation: BackendMutation):
    if state.terminal:
        return []
    page = state.row_ids[state.offset:state.offset + state.limit]
    queries = 1
    fallback = False
    if page:
        total = len(state.row_ids)
    elif state.offset == 0:
        total = 0
    elif mutation == "search-deep-count-fallback-removed":
        total = 0
    else:
        total = len(state.row_ids)
        queries = 2
        fallback = True
    action = (
        f"window-count page query returns {len(page)} rows"
        + ("; the deep empty page runs the exact COUNT fallback" if fallback else "")
    )
    if mutation == "search-deep-count-fallback-removed" and not page and state.offset > 0:
        action = "mutation: the deep empty page has no window row, so removing the COUNT fallback reports total as zero"
    return [(action, replace(
        state,
        terminal=True,
        result_ids=page,
        total=total,
        query_count=queries,
        fallback_used=fallback,
    ))]


@dataclass(frozen=True)
class ApprovalRow:
    ident: int
    created_tick: int


APPROVAL_ROWS = (
    ApprovalRow(3, 100),
    ApprovalRow(2, 100),
    ApprovalRow(1, 100),
    ApprovalRow(4, 90),
)
APPROVAL_PAGE_SIZE = 2
APPROVAL_CANONICAL_IDS = tuple(row.ident for row in sorted(APPROVAL_ROWS, key=lambda row: (-row.created_tick, -row.ident)))


@dataclass(frozen=True)
class ApprovalPaginationState:
    page_index: int = 0
    emitted: tuple[int, ...] = ()
    done: bool = False


def _approval_order_permutations(rows: tuple[ApprovalRow, ...]) -> tuple[tuple[ApprovalRow, ...], ...]:
    ticks = sorted({row.created_tick for row in rows}, reverse=True)
    per_tick = []
    for tick in ticks:
        group = tuple(row for row in rows if row.created_tick == tick)
        per_tick.append(tuple(permutations(group)))
    return tuple(
        tuple(row for groups in combo for row in groups)
        for combo in product(*per_tick)
    )


def _approval_steps(state: ApprovalPaginationState, mutation: BackendMutation):
    if state.done:
        return []
    offset = state.page_index * APPROVAL_PAGE_SIZE
    if mutation == "approval-id-tiebreak-removed":
        orderings = _approval_order_permutations(APPROVAL_ROWS)
    else:
        orderings = (tuple(sorted(APPROVAL_ROWS, key=lambda row: (-row.created_tick, -row.ident))),)
    out = []
    for ordering in orderings:
        page = ordering[offset:offset + APPROVAL_PAGE_SIZE]
        ids = tuple(row.ident for row in page)
        new_offset = offset + APPROVAL_PAGE_SIZE
        done = new_offset >= len(APPROVAL_ROWS)
        order_text = "/".join(str(row.ident) for row in ordering)
        action = f"approval page {state.page_index + 1} uses database tie order {order_text} and emits {ids}"
        if mutation != "approval-id-tiebreak-removed":
            action = f"approval page {state.page_index + 1} uses created_at DESC, id DESC and emits {ids}"
        out.append((action, replace(
            state,
            page_index=state.page_index + 1,
            emitted=state.emitted + ids,
            done=done,
        )))
    return out


BACKEND_INITIAL = ROOM_INITIAL + INT_INITIAL + SEARCH_INITIAL + (ApprovalPaginationState(),)


def _backend_successors(state, mutation: BackendMutation):
    if isinstance(state, RoomCursorState):
        return _room_cursor_steps(state, mutation)
    if isinstance(state, IntBoundaryState):
        return _int_boundary_steps(state, mutation)
    if isinstance(state, SearchWindowState):
        return _search_steps(state, mutation)
    if isinstance(state, ApprovalPaginationState):
        return _approval_steps(state, mutation)
    raise TypeError(state)


def invalid_room_cursors_are_rejected_before_sql(state) -> bool:
    if not isinstance(state, RoomCursorState) or state.scenario not in ROOM_INVALID_SCENARIOS or not state.terminal:
        return True
    return state.rejected and not state.reached_sql


def aware_room_cursor_offsets_are_normalized_to_utc_before_sql(state) -> bool:
    if not isinstance(state, RoomCursorState) or state.scenario not in ROOM_VALID_SCENARIOS or not state.terminal:
        return True
    expected_time, expected_room = EXPECTED_ROOM_NORMALIZED[state.scenario]
    return (
        state.reached_sql
        and not state.rejected
        and state.normalized_created_at == expected_time
        and state.normalized_room_id == expected_room
    )


def valid_room_cursor_predicate_is_strict_composite_successor(state) -> bool:
    if not isinstance(state, RoomCursorState) or state.scenario not in ROOM_VALID_SCENARIOS or not state.terminal:
        return True
    return state.predicate_shape == ("created_at < cursor", "OR", "created_at = cursor AND room_id > cursor_id")


def after_seq_bounds_are_exact_at_rest_and_stream_entries(state) -> bool:
    if not isinstance(state, IntBoundaryState) or state.surface not in AFTER_SEQ_SURFACES or not state.terminal:
        return True
    expected = type(state.value) is int and 0 <= state.value <= MAX_POSTGRES_INTEGER
    return state.accepted == expected and state.rejected != state.accepted


def activity_stream_seq_int4_bounds_are_exact(state) -> bool:
    if not isinstance(state, IntBoundaryState) or state.surface != "activity-stream-seq" or not state.terminal:
        return True
    expected = type(state.value) is int and 0 <= state.value <= MAX_POSTGRES_INTEGER
    return state.accepted == expected and state.rejected != state.accepted


def checkpoint_head_and_entry_count_int4_bounds_are_exact(state) -> bool:
    if not isinstance(state, IntBoundaryState) or state.surface not in {"checkpoint-head-seq", "checkpoint-entry-count"}:
        return True
    if not state.terminal:
        return True
    expected = type(state.value) is int and 0 <= state.value <= MAX_POSTGRES_INTEGER
    return state.accepted == expected and state.rejected != state.accepted


def invalid_int4_inputs_never_reach_postgresql(state) -> bool:
    if not isinstance(state, IntBoundaryState):
        return True
    valid = type(state.value) is int and 0 <= state.value <= MAX_POSTGRES_INTEGER
    return valid or not state.reached_postgres


def search_window_and_fallback_match_independent_count_and_slice(state) -> bool:
    if not isinstance(state, SearchWindowState) or not state.terminal:
        return True
    expected_page = state.row_ids[state.offset:state.offset + state.limit]
    return state.result_ids == expected_page and state.total == len(state.row_ids)


def search_query_count_and_fallback_are_exact(state) -> bool:
    if not isinstance(state, SearchWindowState) or not state.terminal:
        return True
    nonempty_page = state.offset < len(state.row_ids)
    should_fallback = not nonempty_page and state.offset > 0
    expected_queries = 2 if should_fallback else 1
    return state.query_count == expected_queries and state.fallback_used == should_fallback


def approval_pagination_is_canonical_disjoint_and_complete(state) -> bool:
    if not isinstance(state, ApprovalPaginationState) or not state.done:
        return True
    return (
        state.emitted == APPROVAL_CANONICAL_IDS
        and len(state.emitted) == len(set(state.emitted)) == len(APPROVAL_ROWS)
    )


def fmt_backend_state(state) -> str:
    if isinstance(state, RoomCursorState):
        return (
            f"room-cursor={state.scenario}, rejected={state.rejected}, sql={state.reached_sql}, "
            f"normalized={state.normalized_created_at}/{state.normalized_room_id}"
        )
    if isinstance(state, IntBoundaryState):
        return (
            f"int={state.surface}:{state.value}, accepted={state.accepted}, "
            f"rejected={state.rejected}, postgres={state.reached_postgres}"
        )
    if isinstance(state, SearchWindowState):
        return (
            f"search total_rows={len(state.row_ids)}, offset={state.offset}, limit={state.limit}, "
            f"results={state.result_ids}, total={state.total}, queries={state.query_count}"
        )
    if isinstance(state, ApprovalPaginationState):
        return f"approval page={state.page_index}, emitted={state.emitted}, done={state.done}"
    return repr(state)


def _backend_check(invariant: str, predicate, mutation: BackendMutation = "none"):
    return bfs_check(
        model=BACKEND_MODEL,
        invariant=invariant,
        initial=BACKEND_INITIAL,
        successors=lambda state: _backend_successors(state, mutation),
        holds=predicate,
    )


ENGINE_SPECS = (
    ("outbound URL policy accepts exactly credential-free HTTPS and exact loopback HTTP inputs", url_policy_boundary_is_exact),
    ("public cleartext credential-bearing non-HTTP and non-loopback URLs never reach fetch", denied_http_urls_never_reach_fetch),
    ("all three HTTP engine paths run the URL policy before the first fetch", http_engines_run_policy_before_first_fetch),
    ("all three HTTP engine paths set redirect error before the first network request", every_http_fetch_disables_redirect_following),
    ("a redirect target never receives API keys webhook signatures or room prompts", redirect_targets_never_receive_secret_or_prompt),
    ("a malicious Codex output symlink never reads or returns the host target", codex_symlink_never_reads_host_target),
    ("a FIFO directory or other non-regular Codex output object is never accepted", codex_nonregular_output_is_never_accepted),
    ("Codex output failures close with cli_output_missing and remove the output path", codex_output_failures_close_with_missing_code_and_cleanup),
    ("Claude and Codex never publish truncated child output as a reply", claude_and_codex_truncation_never_becomes_reply),
    ("Gemini and generic CLI agents never publish truncated child output as a reply", gemini_and_cli_agent_truncation_never_becomes_reply),
)

CLI_SPECS = (
    ("POSIX probe child environments contain only PATH and the exact whitelist with zero secrets", posix_probe_environment_is_exact_and_secret_free),
    ("Windows probe child environments contain only PATH and the exact whitelist with zero secrets", windows_probe_environment_is_exact_and_secret_free),
    ("knownAgents version and line probes reach spawn through probeChildEnv", known_agents_probes_use_probe_child_env),
    ("discoverAssistants version probes reach spawn through probeChildEnv", discovery_probes_use_probe_child_env),
    ("owner API port normalization accepts exactly decimal ports 1 through 65535 and canonicalizes them", owner_port_normalization_is_exact),
    ("malformed injected and out-of-range owner ports never reach fetch", invalid_owner_ports_never_reach_fetch),
    ("all five owner console API paths use loopback two-second timeout and redirect error", owner_requests_use_loopback_timeout_and_no_redirects),
    ("owner console JSON responses are bounded and oversize bodies are never accepted", owner_json_reads_are_bounded),
    ("JSON CLI errors use exact safe structured reasons and never echo private paths or secrets", json_cli_errors_use_safe_reasons_without_private_paths),
    ("join human output and up config failures use closed details without private paths or secrets", join_human_and_up_errors_never_leak_raw_paths_or_secrets),
)

BACKEND_SPECS = (
    ("naive malformed NUL-carrying and over-long room cursor components are rejected before SQL", invalid_room_cursors_are_rejected_before_sql),
    ("valid offset-bearing room cursors are normalized to UTC before SQL", aware_room_cursor_offsets_are_normalized_to_utc_before_sql),
    ("valid room cursors compile to the strict created_at then room_id composite successor predicate", valid_room_cursor_predicate_is_strict_composite_successor),
    ("REST and streaming after_seq inputs accept exactly the signed INT4 range", after_seq_bounds_are_exact_at_rest_and_stream_entries),
    ("activity stream_seq accepts exactly the signed INT4 range", activity_stream_seq_int4_bounds_are_exact),
    ("checkpoint head_seq and entry_count accept exactly the signed INT4 range", checkpoint_head_and_entry_count_int4_bounds_are_exact),
    ("negative and INT4-overrange inputs never reach PostgreSQL", invalid_int4_inputs_never_reach_postgresql),
    ("window-count search pages and deep-page fallbacks equal independent slice and COUNT results", search_window_and_fallback_match_independent_count_and_slice),
    ("search uses one query for first or nonempty pages and COUNT fallback exactly for deep empty pages", search_query_count_and_fallback_are_exact),
    ("approval pagination follows one canonical deterministic order with no duplicate or missing stable rows", approval_pagination_is_canonical_disjoint_and_complete),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_engine_check(name, predicate), fmt_engine_state, "proved") for name, predicate in ENGINE_SPECS]
        checks.extend((_cli_check(name, predicate), fmt_cli_state, "proved") for name, predicate in CLI_SPECS)
        checks.extend((_backend_check(name, predicate), fmt_backend_state, "proved") for name, predicate in BACKEND_SPECS)
        return checks

    engine_variants = (
        (
            "allow-public-http",
            "mutation allowing public cleartext HTTP breaks the exact outbound URL boundary",
            url_policy_boundary_is_exact,
        ),
        (
            "accept-url-credentials",
            "mutation accepting userinfo credentials breaks the exact outbound URL boundary",
            url_policy_boundary_is_exact,
        ),
        (
            "redirect-error-removed",
            "mutation removing redirect error forwards a secret-bearing request to the redirect target",
            redirect_targets_never_receive_secret_or_prompt,
        ),
        (
            "follow-symlink",
            "mutation removing O_NOFOLLOW reads the host target through a Codex output symlink",
            codex_symlink_never_reads_host_target,
        ),
        (
            "regular-file-check-removed",
            "mutation removing the regular-file fstat check accepts a non-regular Codex output object",
            codex_nonregular_output_is_never_accepted,
        ),
        (
            "truncation-accepted",
            "mutation accepting truncated output publishes a partial CLI answer",
            claude_and_codex_truncation_never_becomes_reply,
        ),
    )
    cli_variants = (
        (
            "probe-env-passthrough",
            "mutation passing process.env leaks wallet hub and unknown secret variables into a probe child",
            posix_probe_environment_is_exact_and_secret_free,
        ),
        (
            "owner-invalid-port-accepted",
            "mutation accepting an invalid owner port reaches fetch before validation failure",
            invalid_owner_ports_never_reach_fetch,
        ),
        (
            "owner-timeout-redirect-removed",
            "mutation removing the owner API timeout and redirect error weakens every owner-console request",
            owner_requests_use_loopback_timeout_and_no_redirects,
        ),
        (
            "owner-json-unbounded",
            "mutation removing bounded JSON reading accepts an oversize owner-console response",
            owner_json_reads_are_bounded,
        ),
        (
            "cli-raw-error-exposed",
            "mutation echoing raw CLI exceptions exposes private paths or secrets in JSON mode",
            json_cli_errors_use_safe_reasons_without_private_paths,
        ),
        (
            "join-up-raw-detail-exposed",
            "mutation echoing raw join or up details exposes private host paths",
            join_human_and_up_errors_never_leak_raw_paths_or_secrets,
        ),
    )
    backend_variants = (
        (
            "accept-naive-room-cursor",
            "mutation accepting a naive room cursor lets it reach SQL without UTC normalization",
            invalid_room_cursors_are_rejected_before_sql,
        ),
        (
            "remove-int4-upper-bound",
            "mutation removing the signed INT4 upper bound lets an overrange input reach PostgreSQL",
            invalid_int4_inputs_never_reach_postgresql,
        ),
        (
            "search-deep-count-fallback-removed",
            "mutation removing the deep empty-page COUNT fallback reports zero instead of the exact total",
            search_window_and_fallback_match_independent_count_and_slice,
        ),
        (
            "approval-id-tiebreak-removed",
            "mutation removing the approval id tie-breaker duplicates and omits rows across tied pages",
            approval_pagination_is_canonical_disjoint_and_complete,
        ),
        (
            "after-seq-negative-accepted",
            "mutation accepting a negative after_seq violates the exact REST and streaming cursor boundary",
            after_seq_bounds_are_exact_at_rest_and_stream_entries,
        ),
        (
            "stream-seq-upper-removed",
            "mutation removing the stream_seq upper bound violates the exact activity INT4 boundary",
            activity_stream_seq_int4_bounds_are_exact,
        ),
    )

    checks = []
    for mutation, invariant, predicate in engine_variants:
        checks.append((_engine_check(invariant, predicate, mutation), fmt_engine_state, "counterexample"))
    for mutation, invariant, predicate in cli_variants:
        checks.append((_cli_check(invariant, predicate, mutation), fmt_cli_state, "counterexample"))
    for mutation, invariant, predicate in backend_variants:
        checks.append((_backend_check(invariant, predicate, mutation), fmt_backend_state, "counterexample"))
    return checks
