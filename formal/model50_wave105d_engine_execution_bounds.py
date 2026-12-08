"""Model 50 — Wave 105D CLI engine isolation, pre-cancel, and HTTP close bounds.

Grounding in Wave 105D (PR #325) on origin/main:

- ``workers/xmtp-member/src/engines/cliAgentSpecs.ts`` now makes
  ``providerEnvKeys`` a per-Agent capability whitelist.  Single-provider CLIs
  such as ``dsh`` and ``qoder`` list only their own provider key, while
  ``copilot-cli`` has no provider key and receives only its declared
  GitHub/Copilot settings.
- ``workers/xmtp-member/src/engines/cliEngines.ts`` builds the child
  environment from ``LANG``/``TERM``, the spec's own ``providerEnvKeys`` and
  ``envKeys``, plus ``HOME`` and the computed minimal ``PATH``.  It no longer
  copies the whole provider-key catalog into every CLI.  ``runCli`` checks a
  pre-aborted signal before ``spawn`` and rejects with ``AbortError``.
- ``workers/xmtp-member/src/engines/httpEngines.ts`` and
  ``workers/xmtp-member/src/modelComplete.ts`` await ``closeResponseBody`` for
  every non-2xx response before throwing the status-only error, releasing
  keep-alive resources instead of leaking an unread body.

Finite scope: environment variables and process events are symbolic.  The
process proof covers spawn ordering, cancellation ordering, and the exact key
set crossing the child-process boundary; it does not model libc process
creation.  HTTP cancellation is modeled as the awaited close attempt exposed
by ``closeResponseBody``; a stream whose cancel operation itself fails is
outside the finite lattice because the source intentionally treats cleanup as
best-effort.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CLI_ENV_MODEL = "wave105d-cli-agent-provider-env-isolation-boundary"
CLI_ABORT_MODEL = "wave105d-cli-precancel-abort-before-spawn-boundary"
HTTP_CLOSE_MODEL = "wave105d-http-error-response-close-before-throw-boundary"

CliEnvMutation = Literal[
    "none",
    "all-provider-keys-passed",
    "member-secret-passthrough",
    "envkeys-omitted",
    "raw-parent-path",
]
CliAbortMutation = Literal[
    "none",
    "preabort-spawns",
    "preabort-wrong-error",
    "abort-no-kill",
    "abort-resolves",
]
HttpCloseMutation = Literal[
    "none",
    "close-omitted",
    "close-not-awaited",
    "raw-body-in-error",
    "success-body-canceled",
]


# ── Machine 1: per-spec provider environment isolation ───────────────────────

PROVIDER_ENV_KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "GROQ_API_KEY",
    "MINIMAX_API_KEY",
    "DASHSCOPE_API_KEY",
)

# key -> (declared providerEnvKeys, declared envKeys, single-provider boundary)
CLI_SPEC_TABLE = {
    "copilot-cli": ((), ("GH_TOKEN", "GITHUB_TOKEN", "COPILOT_MODEL"), True),
    "dsh": (("DEEPSEEK_API_KEY",), ("DSH_HOME",), True),
    "qoder": (("DASHSCOPE_API_KEY",), ("QODER_API_KEY",), True),
    "qwen-code": (("OPENAI_API_KEY", "OPENAI_BASE_URL", "DASHSCOPE_API_KEY"), ("QWEN_CODE_AUTH_TYPE", "OPENAI_MODEL"), False),
    "opencode": (PROVIDER_ENV_KEYS, ("OPENCODE_CONFIG", "OPENCODE_MODEL", "OPENCODE_PERMISSION"), False),
}

MEMBER_SECRET_KEYS = (
    "XMTP_WALLET_KEY",
    "XMTP_DB_ENCRYPTION_KEY",
    "HUB_TOKEN",
    "MAPR_AGENT_TOKEN",
    "MAPR_SEAT_ID",
)

ALL_SPEC_KEYS = tuple(sorted({key for providers, extras, _single in CLI_SPEC_TABLE.values() for key in providers + extras}))
PARENT_ENV_KEYS = frozenset(
    PROVIDER_ENV_KEYS
    + tuple(ALL_SPEC_KEYS)
    + MEMBER_SECRET_KEYS
    + ("LANG", "TERM", "HOME", "PATH")
)


@dataclass(frozen=True)
class CliEnvState:
    spec: str
    stage: str = "input"  # input / env-built / spawned / terminal
    child_keys: frozenset[str] = frozenset()
    path_source: str = ""
    events: tuple[str, ...] = ()
    terminal: bool = False


CLI_ENV_INITIAL = tuple(CliEnvState(spec) for spec in CLI_SPEC_TABLE)


def _cli_env_steps(state: CliEnvState, mutation: CliEnvMutation) -> Iterable[tuple[str, CliEnvState]]:
    if state.terminal:
        return
    providers, extras, _single = CLI_SPEC_TABLE[state.spec]

    if state.stage == "input":
        visible_providers = PROVIDER_ENV_KEYS if mutation == "all-provider-keys-passed" else providers
        visible_extras = () if mutation == "envkeys-omitted" else extras
        requested = ["LANG", "TERM", *visible_providers, *visible_extras]
        if mutation == "member-secret-passthrough":
            requested.extend(MEMBER_SECRET_KEYS)
        keys = {key for key in requested if key in PARENT_ENV_KEYS}
        if "HOME" in PARENT_ENV_KEYS:
            keys.add("HOME")
        keys.add("PATH")
        path_source = "raw-parent" if mutation == "raw-parent-path" else "minimal-expanded"
        action = "cliAgentEnv copies LANG TERM and exactly the spec providerEnvKeys and envKeys"
        if mutation == "all-provider-keys-passed":
            action = "mutation: every provider credential is copied into a single-provider CLI"
        elif mutation == "member-secret-passthrough":
            action = "mutation: member pairing secrets are copied into the CLI child"
        elif mutation == "envkeys-omitted":
            action = "mutation: the spec's declared envKeys are omitted"
        yield action, replace(
            state,
            stage="env-built",
            events=state.events + ("build-child-env",),
            child_keys=frozenset(keys),
            path_source=path_source,
        )
        return

    if state.stage == "env-built":
        yield "cliAgentEngine passes the constructed environment to runCli", replace(
            state,
            stage="spawned",
            events=state.events + ("runCli-receives-env",),
        )
        return

    if state.stage == "spawned":
        yield "the one-shot CLI invocation finishes", replace(
            state,
            stage="terminal",
            terminal=True,
            events=state.events + ("cli-invocation-complete",),
        )


def single_provider_cli_never_receives_unrelated_provider_keys(state: CliEnvState) -> bool:
    if not state.terminal:
        return True
    providers, _extras, single = CLI_SPEC_TABLE[state.spec]
    if not single:
        return True
    unrelated = set(PROVIDER_ENV_KEYS) - set(providers)
    return not (set(state.child_keys) & unrelated)


def child_environment_is_exactly_the_declared_whitelist_plus_minimal_base(state: CliEnvState) -> bool:
    if not state.terminal:
        return True
    providers, extras, _single = CLI_SPEC_TABLE[state.spec]
    allowed = {"LANG", "TERM", "HOME", "PATH", *providers, *extras}
    actual = set(state.child_keys)
    missing_declared = {key for key in (*providers, *extras) if key in PARENT_ENV_KEYS and key not in actual}
    return actual <= allowed and not missing_declared


def member_pairing_and_xmtp_secrets_never_cross_cli_child_boundary(state: CliEnvState) -> bool:
    if not state.terminal:
        return True
    return not (set(state.child_keys) & set(MEMBER_SECRET_KEYS))


def cli_path_is_computed_minimal_path_not_raw_parent_path(state: CliEnvState) -> bool:
    if not state.terminal:
        return True
    return state.path_source == "minimal-expanded" and "PATH" in state.child_keys and "HOME" in state.child_keys


def fmt_cli_env(state: CliEnvState) -> str:
    keys = ",".join(sorted(state.child_keys)) or "-"
    return f"cli-env[{state.spec}, keys={keys}, path={state.path_source or '-'}]"


# ── Machine 2: pre-cancelled CLI invocation fails before spawn ───────────────


@dataclass(frozen=True)
class CliAbortFixture:
    preaborted: bool
    binary_exists: bool
    abort_after_spawn: bool
    lingers_after_term: bool = False


CLI_ABORT_CASES = {
    "preaborted-missing-binary": CliAbortFixture(True, False, False),
    "preaborted-valid-binary": CliAbortFixture(True, True, False),
    "clean-valid-binary": CliAbortFixture(False, True, False),
    "abort-after-spawn-close-fast": CliAbortFixture(False, True, True, False),
    "abort-after-spawn-lingering": CliAbortFixture(False, True, True, True),
}


@dataclass(frozen=True)
class CliAbortState:
    scenario: str
    stage: str = "entry"  # entry / spawned / abort-signalled / term-sent / grace-expired / closed / terminal
    events: tuple[str, ...] = ()
    spawn_count: int = 0
    error_name: str = ""
    resolved: bool = False
    shell: bool | None = None
    detached_posix: bool | None = None
    piped_stdio: bool = False
    term_sent: bool = False
    kill_sent: bool = False
    terminal: bool = False


CLI_ABORT_INITIAL = tuple(CliAbortState(case) for case in CLI_ABORT_CASES)


def _cli_abort_finish(state: CliAbortState, **updates) -> CliAbortState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _spawn_config() -> dict[str, object]:
    return {
        "spawn_count": 1,
        "shell": False,
        "detached_posix": True,
        "piped_stdio": True,
    }


def _cli_abort_steps(state: CliAbortState, mutation: CliAbortMutation) -> Iterable[tuple[str, CliAbortState]]:
    if state.terminal:
        return
    fixture = CLI_ABORT_CASES[state.scenario]

    if state.stage == "entry":
        if fixture.preaborted and mutation == "preabort-wrong-error":
            yield "mutation: a pre-cancelled call surfaces the missing binary error instead of AbortError", _cli_abort_finish(
                state,
                events=state.events + ("precancel-check", "mutation-enoent-escapes"),
                error_name="ENOENT",
            )
            return
        if fixture.preaborted and mutation != "preabort-spawns":
            yield "the pre-spawn signal check rejects with AbortError before spawn", _cli_abort_finish(
                state,
                events=state.events + ("precancel-check", "reject-AbortError"),
                error_name="AbortError",
            )
            return
        action = "spawn starts the CLI without a shell using pipe stdio and a detached POSIX process group"
        if fixture.preaborted:
            action = "mutation: a pre-cancelled call reaches spawn"
        yield action, replace(
            state,
            stage="spawned",
            events=state.events + ("precancel-check", "spawn"),
            **_spawn_config(),
        )
        return

    if state.stage == "spawned":
        if not fixture.abort_after_spawn:
            yield "the uncancelled child closes successfully and resolves its bounded output", _cli_abort_finish(
                state,
                events=state.events + ("child-close", "resolve-output"),
                resolved=True,
            )
            return
        yield "the abort signal fires after spawn", replace(
            state,
            stage="abort-signalled",
            events=state.events + ("abort-signal",),
        )
        return

    if state.stage == "abort-signalled":
        if mutation == "abort-no-kill":
            yield "mutation: abort neither SIGTERMs nor escalates the child", replace(
                state,
                stage="closed",
                events=state.events + ("mutation-no-termination",),
            )
            return
        yield "abort sends SIGTERM to the child and process group and arms the bounded SIGKILL timer", replace(
            state,
            stage="term-sent",
            events=state.events + ("SIGTERM", "arm-SIGKILL-timer"),
            term_sent=True,
        )
        return

    if state.stage == "term-sent":
        if fixture.lingers_after_term:
            yield "a child still running after the grace period receives SIGKILL", replace(
                state,
                stage="closed",
                events=state.events + ("SIGKILL-after-grace", "child-close"),
                kill_sent=True,
            )
            return
        yield "the child closes before the grace timer", replace(
            state,
            stage="closed",
            events=state.events + ("child-close", "clear-SIGKILL-timer"),
        )
        return

    if state.stage == "closed":
        if mutation == "abort-resolves":
            yield "mutation: close after abort resolves as success", _cli_abort_finish(
                state,
                events=state.events + ("mutation-resolve-after-abort",),
                resolved=True,
            )
            return
        yield "close after abort rejects with AbortError even if the child exited zero", _cli_abort_finish(
            state,
            events=state.events + ("reject-AbortError",),
            error_name="AbortError",
        )


def pre_cancelled_cli_calls_fail_with_abort_error_and_zero_spawns(state: CliAbortState) -> bool:
    if not state.terminal or not CLI_ABORT_CASES[state.scenario].preaborted:
        return True
    return state.error_name == "AbortError" and state.spawn_count == 0 and not state.resolved


def aborted_cli_calls_never_resolve_successfully(state: CliAbortState) -> bool:
    if not state.terminal:
        return True
    fixture = CLI_ABORT_CASES[state.scenario]
    if not fixture.preaborted and not fixture.abort_after_spawn:
        return True
    return not state.resolved and state.error_name == "AbortError"


def post_spawn_abort_uses_sigterm_grace_sigkill_before_abort_error(state: CliAbortState) -> bool:
    if not state.terminal or not CLI_ABORT_CASES[state.scenario].abort_after_spawn:
        return True
    events = state.events
    if "SIGTERM" not in events or "child-close" not in events:
        return False
    if events.index("SIGTERM") > events.index("child-close"):
        return False
    if CLI_ABORT_CASES[state.scenario].lingers_after_term:
        if not state.kill_sent or "SIGKILL-after-grace" not in events:
            return False
        if events.index("SIGTERM") > events.index("SIGKILL-after-grace"):
            return False
        if events.index("SIGKILL-after-grace") > events.index("child-close"):
            return False
    return state.term_sent and state.error_name == "AbortError"


def cli_spawn_shape_is_shell_free_piped_and_detached_on_posix(state: CliAbortState) -> bool:
    if not state.terminal or state.spawn_count == 0:
        return True
    return state.shell is False and state.detached_posix is True and state.piped_stdio and "spawn" in state.events


def fmt_cli_abort(state: CliAbortState) -> str:
    return (
        f"cli-abort[{state.scenario}, stage={state.stage}, spawns={state.spawn_count}, "
        f"error={state.error_name or '-'}, resolved={state.resolved}, term={state.term_sent}, kill={state.kill_sent}]"
    )


# ── Machine 3: non-2xx HTTP responses close before throwing ──────────────────


@dataclass(frozen=True)
class HttpFixture:
    surface: str  # openai-compatible / webhook / model-complete
    status: int
    body_has_secret: bool


HTTP_CASES = {
    "openai-500-secret-body": HttpFixture("openai-compatible", 500, True),
    "openai-200-valid-json": HttpFixture("openai-compatible", 200, False),
    "webhook-400-secret-body": HttpFixture("webhook", 400, True),
    "webhook-200-valid-json": HttpFixture("webhook", 200, False),
    "model-503-secret-body": HttpFixture("model-complete", 503, True),
    "model-200-valid-json": HttpFixture("model-complete", 200, False),
}


@dataclass(frozen=True)
class HttpState:
    scenario: str
    stage: str = "responded"  # responded / closing / error / parse / terminal
    events: tuple[str, ...] = ()
    close_started: bool = False
    close_completed: bool = False
    body_cancelled: bool = False
    error_escaped: bool = False
    error_text: str = ""
    error_contains_secret: bool = False
    parsed: bool = False
    terminal: bool = False


HTTP_INITIAL = tuple(HttpState(case) for case in HTTP_CASES)


def _http_finish(state: HttpState, **updates) -> HttpState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _http_error_text(fixture: HttpFixture, mutation: HttpCloseMutation) -> tuple[str, bool]:
    if mutation == "raw-body-in-error" and fixture.body_has_secret:
        return f"status {fixture.status} raw response body with apiKey", True
    return f"status {fixture.status}", False


def _http_steps(state: HttpState, mutation: HttpCloseMutation) -> Iterable[tuple[str, HttpState]]:
    if state.terminal:
        return
    fixture = HTTP_CASES[state.scenario]
    ok = 200 <= fixture.status <= 299

    if state.stage == "responded":
        if ok:
            if mutation == "success-body-canceled":
                yield "mutation: the successful response body is canceled before bounded parsing", _http_finish(
                    state,
                    events=state.events + ("cancel-success-body", "parse-failed"),
                    close_started=True,
                    close_completed=True,
                    body_cancelled=True,
                    error_escaped=True,
                    error_text="parse failed",
                )
                return
            yield "a 2xx response enters the bounded JSON reader without using the error-close path", replace(
                state,
                stage="parse",
                events=state.events + ("readJsonResponseBounded",),
            )
            return

        error_text, leaks = _http_error_text(fixture, mutation)
        if mutation == "close-omitted":
            yield "mutation: the non-2xx body is never closed before throw", _http_finish(
                state,
                events=state.events + ("throw-status-error",),
                error_escaped=True,
                error_text=error_text,
                error_contains_secret=leaks,
            )
            return
        if mutation == "close-not-awaited":
            yield "mutation: throw escapes after close starts but before close completes", _http_finish(
                state,
                events=state.events + ("closeResponseBody-start", "throw-status-error"),
                close_started=True,
                error_escaped=True,
                error_text=error_text,
                error_contains_secret=leaks,
            )
            return
        yield "the non-2xx response enters closeResponseBody before any error escapes", replace(
            state,
            stage="closing",
            events=state.events + ("closeResponseBody-start",),
            close_started=True,
        )
        return

    if state.stage == "closing":
        yield "the response body cancellation is awaited to completion", replace(
            state,
            stage="error",
            events=state.events + ("closeResponseBody-complete",),
            close_completed=True,
            body_cancelled=True,
        )
        return

    if state.stage == "error":
        error_text, leaks = _http_error_text(fixture, mutation)
        yield "only the status-only engine error escapes after body close", _http_finish(
            state,
            events=state.events + ("throw-status-error",),
            error_escaped=True,
            error_text=error_text,
            error_contains_secret=leaks,
        )
        return

    if state.stage == "parse":
        yield "the bounded reader parses the successful body and returns the projected text field", _http_finish(
            state,
            events=state.events + ("parse-json", "return-text"),
            parsed=True,
        )


def non_2xx_responses_close_their_body_exactly_once_on_every_engine_surface(state: HttpState) -> bool:
    if not state.terminal or 200 <= HTTP_CASES[state.scenario].status <= 299:
        return True
    return (
        state.close_started
        and state.close_completed
        and state.body_cancelled
        and state.events.count("closeResponseBody-start") == 1
        and state.events.count("closeResponseBody-complete") == 1
    )


def http_error_never_escapes_before_response_close_completion(state: HttpState) -> bool:
    if not state.terminal or 200 <= HTTP_CASES[state.scenario].status <= 299:
        return True
    return (
        "closeResponseBody-complete" in state.events
        and "throw-status-error" in state.events
        and state.events.index("closeResponseBody-complete") < state.events.index("throw-status-error")
    )


def http_error_text_is_status_only_and_never_contains_body_or_credentials(state: HttpState) -> bool:
    if not state.terminal or not state.error_escaped:
        return True
    fixture = HTTP_CASES[state.scenario]
    if 200 <= fixture.status <= 299:
        return True
    return str(fixture.status) in state.error_text and not state.error_contains_secret and "apiKey" not in state.error_text and "raw response body" not in state.error_text


def successful_http_responses_use_bounded_json_without_error_body_cancellation(state: HttpState) -> bool:
    if not state.terminal or not (200 <= HTTP_CASES[state.scenario].status <= 299):
        return True
    return (
        state.parsed
        and not state.body_cancelled
        and not state.close_started
        and "readJsonResponseBounded" in state.events
        and state.events.index("readJsonResponseBounded") < state.events.index("parse-json")
    )


def fmt_http(state: HttpState) -> str:
    fixture = HTTP_CASES[state.scenario]
    return (
        f"http[{fixture.surface}, status={fixture.status}, close={state.close_completed}, "
        f"cancelled={state.body_cancelled}, error={state.error_text or '-'}, parsed={state.parsed}]"
    )


# ── Harness ──────────────────────────────────────────────────────────────────


def _cli_env_check(invariant: str, predicate, mutation: CliEnvMutation = "none"):
    return bfs_check(
        model=CLI_ENV_MODEL if mutation == "none" else f"{CLI_ENV_MODEL}/{mutation}",
        invariant=invariant,
        initial=CLI_ENV_INITIAL,
        successors=lambda state: _cli_env_steps(state, mutation),
        holds=predicate,
    )


def _cli_abort_check(invariant: str, predicate, mutation: CliAbortMutation = "none"):
    return bfs_check(
        model=CLI_ABORT_MODEL if mutation == "none" else f"{CLI_ABORT_MODEL}/{mutation}",
        invariant=invariant,
        initial=CLI_ABORT_INITIAL,
        successors=lambda state: _cli_abort_steps(state, mutation),
        holds=predicate,
    )


def _http_close_check(invariant: str, predicate, mutation: HttpCloseMutation = "none"):
    return bfs_check(
        model=HTTP_CLOSE_MODEL if mutation == "none" else f"{HTTP_CLOSE_MODEL}/{mutation}",
        invariant=invariant,
        initial=HTTP_INITIAL,
        successors=lambda state: _http_steps(state, mutation),
        holds=predicate,
    )


CLI_ENV_SPECS = (
    ("single provider cli never receives unrelated provider keys", single_provider_cli_never_receives_unrelated_provider_keys),
    ("child environment is exactly the declared whitelist plus minimal base", child_environment_is_exactly_the_declared_whitelist_plus_minimal_base),
    ("member pairing and xmtp secrets never cross cli child boundary", member_pairing_and_xmtp_secrets_never_cross_cli_child_boundary),
    ("cli path is computed minimal path not raw parent path", cli_path_is_computed_minimal_path_not_raw_parent_path),
)

CLI_ABORT_SPECS = (
    ("pre cancelled cli calls fail with abort error and zero spawns", pre_cancelled_cli_calls_fail_with_abort_error_and_zero_spawns),
    ("aborted cli calls never resolve successfully", aborted_cli_calls_never_resolve_successfully),
    ("post spawn abort uses sigterm grace sigkill before abort error", post_spawn_abort_uses_sigterm_grace_sigkill_before_abort_error),
    ("cli spawn shape is shell free piped and detached on posix", cli_spawn_shape_is_shell_free_piped_and_detached_on_posix),
)

HTTP_CLOSE_SPECS = (
    ("non 2xx responses close their body exactly once on every engine surface", non_2xx_responses_close_their_body_exactly_once_on_every_engine_surface),
    ("http error never escapes before response close completion", http_error_never_escapes_before_response_close_completion),
    ("http error text is status only and never contains body or credentials", http_error_text_is_status_only_and_never_contains_body_or_credentials),
    ("successful http responses use bounded json without error body cancellation", successful_http_responses_use_bounded_json_without_error_body_cancellation),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_cli_env_check(name, predicate), fmt_cli_env, "proved") for name, predicate in CLI_ENV_SPECS]
        checks.extend((_cli_abort_check(name, predicate), fmt_cli_abort, "proved") for name, predicate in CLI_ABORT_SPECS)
        checks.extend((_http_close_check(name, predicate), fmt_http, "proved") for name, predicate in HTTP_CLOSE_SPECS)
        return checks

    cli_env_variants = (
        ("all-provider-keys-passed", "mutation passing every provider key leaks unrelated credentials into single-provider CLIs", single_provider_cli_never_receives_unrelated_provider_keys),
        ("member-secret-passthrough", "mutation passing member secrets crosses the child process trust boundary", member_pairing_and_xmtp_secrets_never_cross_cli_child_boundary),
        ("envkeys-omitted", "mutation omitting declared envKeys breaks the exact environment whitelist", child_environment_is_exactly_the_declared_whitelist_plus_minimal_base),
        ("raw-parent-path", "mutation using raw parent PATH violates the computed minimal PATH boundary", cli_path_is_computed_minimal_path_not_raw_parent_path),
    )
    cli_abort_variants = (
        ("preabort-spawns", "mutation spawning a pre-cancelled CLI violates fail-fast cancellation", pre_cancelled_cli_calls_fail_with_abort_error_and_zero_spawns),
        ("preabort-wrong-error", "mutation surfacing ENOENT hides the pre-cancellation AbortError", pre_cancelled_cli_calls_fail_with_abort_error_and_zero_spawns),
        ("abort-no-kill", "mutation skipping SIGTERM and SIGKILL orphan cleanup violates abort termination ordering", post_spawn_abort_uses_sigterm_grace_sigkill_before_abort_error),
        ("abort-resolves", "mutation resolving after abort violates cancellation result semantics", aborted_cli_calls_never_resolve_successfully),
    )
    http_close_variants = (
        ("close-omitted", "mutation omitting closeResponseBody leaks the unread error response", non_2xx_responses_close_their_body_exactly_once_on_every_engine_surface),
        ("close-not-awaited", "mutation throwing before close completion violates close-before-throw ordering", http_error_never_escapes_before_response_close_completion),
        ("raw-body-in-error", "mutation putting the response body in the error leaks credentials", http_error_text_is_status_only_and_never_contains_body_or_credentials),
        ("success-body-canceled", "mutation canceling a successful body breaks bounded success parsing", successful_http_responses_use_bounded_json_without_error_body_cancellation),
    )

    checks = []
    for mutation, invariant, predicate in cli_env_variants:
        checks.append((_cli_env_check(invariant, predicate, mutation), fmt_cli_env, "counterexample"))
    for mutation, invariant, predicate in cli_abort_variants:
        checks.append((_cli_abort_check(invariant, predicate, mutation), fmt_cli_abort, "counterexample"))
    for mutation, invariant, predicate in http_close_variants:
        checks.append((_http_close_check(invariant, predicate, mutation), fmt_http, "counterexample"))
    return checks
