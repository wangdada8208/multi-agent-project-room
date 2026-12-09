"""Model 58 — Wave 113D CLI parsing, strict input, and output boundary.

Grounding in Wave 113D on origin/main:

- ``workers/xmtp-member/src/cli.ts`` removes every ``--json`` token before
  command parsing, enables machine mode only for the flag or ``MAPR_JSON=1``,
  accumulates repeated ``--cap`` values, treats valueless flags as boolean
  ``"true"``, rejects unknown command flags before dispatch, and reduces
  non-mechanical error text to ``command_failed``.
- ``workers/xmtp-member/src/cliJoin.ts`` accepts only decimal safe-integer
  wait/poll values inside their bounds and only bare HTTP(S) hub origins with
  no credentials, path, query, or fragment.  Join output contains status and
  identifiers, never keys, signatures, tokens, or response bodies.
- ``workers/xmtp-member/src/inviteRegistration.ts`` accepts invite tokens only
  in the bounded URL-safe alphabet.

Finite scope: argv and environment are immutable tuples; URL parsing is reduced
to the exact shape predicates pinned by the source anchors.  Every case in the
initial set is exhaustively interpreted, so these are validation proofs over
the complete finite input partition rather than examples.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CLI_MODEL = "wave113d-cli-json-flags-strict-input-output-boundary"

CliMutation = Literal[
    "none",
    "keep-json-flag",
    "loose-env-json",
    "allow-unknown-flag",
    "overwrite-cap",
    "swallow-next-flag",
    "echo-unsafe-error",
    "lenient-integer",
    "lenient-hub-origin",
    "lenient-invite-token",
    "echo-join-secrets",
]

SAFE_REASON_RE = re.compile(r"^[a-z][a-z0-9_]*(?::\d+)?$")
INVITE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_+-]{1,128}$")
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# case -> (args, MAPR_JSON value, raw error, wait, poll, hub, invite)
CLI_CASES = {
    "json-flag-middle": (("up", "--json", "--hub", "https://hub.example"), "", "", "", "", "", ""),
    "json-env-one": (("up", "--hub", "https://hub.example"), "1", "", "", "", "", ""),
    "json-env-zero": (("up", "--hub", "https://hub.example"), "0", "", "", "", "", ""),
    "unknown-flag": (("up", "--hub", "https://hub.example", "--evil", "1"), "", "", "", "", "", ""),
    "repeated-cap": (("up", "--cap", "one", "--cap=two"), "", "", "", "", "", ""),
    "boolean-no-swallow": (("up", "--no-browser", "--hub", "https://hub.example"), "", "", "", "", "", ""),
    "safe-error": (("join",), "", "invalid_join_wait", "", "", "", ""),
    "unsafe-error": (("join",), "", "token=secret\nPRIVATE KEY", "", "", "", ""),
    "join-valid-numbers": (("join", "token"), "", "", "10", "50", "", ""),
    "join-decimal-wait": (("join", "token"), "", "", "1.5", "50", "", ""),
    "join-negative-wait": (("join", "token"), "", "", "-1", "50", "", ""),
    "join-overflow-poll": (("join", "token"), "", "", "10", "999999999999999999999", "", ""),
    "hub-valid": (("join", "token"), "", "", "", "", "https://hub.example", ""),
    "hub-credentials": (("join", "token"), "", "", "", "", "https://user:pass@hub.example", ""),
    "hub-path": (("join", "token"), "", "", "", "", "https://hub.example/path", ""),
    "hub-query": (("join", "token"), "", "", "", "", "https://hub.example/?x=1", ""),
    "hub-ftp": (("join", "token"), "", "", "", "", "ftp://hub.example", ""),
    "invite-bare-valid": (("join", "Ab_+-12"), "", "", "", "", "", "Ab_+-12"),
    "invite-query-valid": (("join", "https://hub.example/rooms/r?invite=Ab_+-12"), "", "", "", "", "", "query:Ab_+-12"),
    "invite-control": (("join", "bad\n"), "", "", "", "", "", "bad\n"),
    "invite-long": (("join", "x129"), "", "", "", "", "", "x" * 129),
    "join-success-output": (("join", "token"), "", "", "", "", "", ""),
    "join-failure-output": (("join", "token"), "", "", "", "", "", ""),
    "unknown-command-json": (("wat", "--json"), "", "", "", "", "", ""),
}

COMMAND_FLAG_ALLOWLIST = {
    "up": {"hub", "pair", "dir", "no-browser", "browser", "cap", "mode"},
    "join": {"hub", "name", "state-dir", "wait", "poll"},
}


@dataclass(frozen=True)
class CliState:
    case: str
    phase: int = 0
    terminal: bool = False
    mode: str = ""
    filtered_args: tuple[str, ...] = ()
    command: str = ""
    flags: tuple[tuple[str, str], ...] = ()
    positional: tuple[str, ...] = ()
    dispatch_attempted: bool = False
    outcome: str = ""
    reason: str = ""
    output: str = ""
    hub_origin: str = ""
    invite_token: str = ""
    events: tuple[str, ...] = ()


CLI_INITIAL = tuple(CliState(case) for case in CLI_CASES)


def _flag_value(flags: tuple[tuple[str, str], ...], key: str) -> str:
    for name, value in reversed(flags):
        if name == key:
            return value
    return ""


def _strict_integer(raw: str, fallback: int, minimum: int, maximum: int, mutation: CliMutation) -> int | None:
    if not raw:
        return fallback
    if mutation == "lenient-integer":
        try:
            value = int(float(raw))
        except ValueError:
            return None
        return value if -10**30 <= value <= 10**30 else None
    if not re.fullmatch(r"\d+", raw):
        return None
    value = int(raw)
    if value < minimum or value > maximum or value > 2**53 - 1:
        return None
    return value


def _strict_hub(raw: str, mutation: CliMutation) -> str | None:
    if mutation == "lenient-hub-origin":
        return raw.strip() or None
    match = re.fullmatch(r"(https?)://([^/?#\s]+)", raw.strip())
    if not match or "@" in match.group(2):
        return None
    if re.search(r"[?#]", raw.strip()) or raw.strip() != raw.strip().rstrip("/"):
        return None
    host = match.group(2)
    if not host or any(ch.isspace() for ch in host):
        return None
    return f"{match.group(1)}://{host}".lower()


def _valid_invite(raw: str, mutation: CliMutation) -> str | None:
    token = raw.removeprefix("query:")
    if mutation == "lenient-invite-token":
        return token
    return token if INVITE_TOKEN_RE.fullmatch(token) else None


def _parse_args(args: tuple[str, ...], mutation: CliMutation) -> tuple[str, tuple[tuple[str, str], ...], tuple[str, ...]]:
    command = args[0] if args else ""
    pairs: list[tuple[str, str]] = []
    positional: list[str] = []
    index = 1
    while index < len(args):
        arg = args[index]
        if arg.startswith("--"):
            raw = arg[2:]
            if "=" in raw:
                key, value = raw.split("=", 1)
                index += 1
            else:
                key = raw
                nxt = args[index + 1] if index + 1 < len(args) else ""
                if nxt and (not nxt.startswith("--") or mutation == "swallow-next-flag"):
                    value = nxt
                    index += 2
                else:
                    value = "true"
                    index += 1
            if key == "cap" and mutation != "overwrite-cap":
                previous = _flag_value(tuple(pairs), "cap")
                value = f"{previous},{value}" if previous else value
                pairs = [(name, old) for name, old in pairs if name != "cap"]
            pairs.append((key, value))
        else:
            positional.append(arg)
            index += 1
    return command, tuple(pairs), tuple(positional)


def cli_steps(state: CliState, mutation: CliMutation) -> Iterable[tuple[str, CliState]]:
    if state.terminal:
        return
    args, env_json, raw_error, wait, poll, hub, invite = CLI_CASES[state.case]

    if state.phase == 0:
        json_flag = "--json" in args
        filtered = args if mutation == "keep-json-flag" else tuple(arg for arg in args if arg != "--json")
        env_selects_json = env_json == "1" or (mutation == "loose-env-json" and bool(env_json))
        mode = "json" if json_flag or env_selects_json else "human"
        yield "strip machine-mode flags before command parsing and select output mode exactly", replace(
            state,
            phase=1,
            mode=mode,
            filtered_args=filtered,
            events=("json-mode-split",),
        )
        return

    if state.phase == 1:
        command, flags, positional = _parse_args(state.filtered_args, mutation)
        allowed = COMMAND_FLAG_ALLOWLIST.get(command)
        unknown = bool(allowed is not None and any(name not in allowed for name, _value in flags))
        dispatch = not unknown or mutation == "allow-unknown-flag"
        outcome = "parsed"
        if unknown:
            outcome = "unknown-flag-accepted" if dispatch else "error"
        yield "parse command flags and enforce the per-command allowlist before dispatch", replace(
            state,
            phase=2,
            command=command,
            flags=flags,
            positional=positional,
            dispatch_attempted=dispatch,
            outcome=outcome,
            reason="" if dispatch else "unknown_flag",
            events=state.events + ("parse-flags", "dispatch-gate"),
        )
        return

    if state.phase == 2:
        outcome = state.outcome
        reason = state.reason
        output = ""
        hub_origin = ""
        invite_token = ""

        if state.case in {"join-valid-numbers", "join-decimal-wait", "join-negative-wait", "join-overflow-poll"}:
            wait_value = _strict_integer(wait, 600, 0, 86_400, mutation)
            poll_value = _strict_integer(poll, 5_000, 50, 60_000, mutation)
            if wait_value is None or poll_value is None:
                outcome, reason = "error", "invalid_join_wait" if wait_value is None else "invalid_join_poll"
            else:
                outcome = "validated"
        elif state.case.startswith("hub-"):
            hub_origin = _strict_hub(hub, mutation) or ""
            outcome = "validated" if hub_origin else "error"
            reason = "" if hub_origin else "invalid_hub_origin"
        elif state.case.startswith("invite-"):
            invite_token = _valid_invite(invite, mutation) or ""
            outcome = "validated" if invite_token else "error"
            reason = "" if invite_token else "invalid_invite_url"
        elif state.case in {"safe-error", "unsafe-error"}:
            if mutation == "echo-unsafe-error":
                reason = raw_error
            else:
                reason = raw_error if SAFE_REASON_RE.fullmatch(raw_error) else "command_failed"
            output = f'{{"ok":false,"reason":"{reason}"}}'
            outcome = "error"
        elif state.case == "join-success-output":
            if mutation == "echo-join-secrets":
                output = '{"ok":true,"agent_token":"mhp_secret","wallet":"0xdeadbeef","signature":"0xsig"}'
            else:
                output = '{"ok":true,"status":"consumed","seat_id":"seat","room_id":"room","address":"0xabc"}'
            outcome = "success"
        elif state.case == "join-failure-output":
            if mutation == "echo-join-secrets":
                output = '{"ok":false,"body":"echoed agent_token=mhp_secret","signature":"0xsig"}'
            else:
                output = '{"ok":false,"reason":"register_failed","status":422}'
            outcome = "error"
        elif state.case == "unknown-command-json":
            output = '{"ok":false,"reason":"unknown_command","command":"wat"}' if state.mode == "json" else "缺少命令。\n\nParlor mapr 命令行"
            outcome = "usage-error"
            reason = "unknown_command"

        yield "apply strict command input validation and mechanical safe output encoding", replace(
            state,
            phase=3,
            outcome=outcome,
            reason=reason,
            output=output,
            hub_origin=hub_origin,
            invite_token=invite_token,
            events=state.events + ("strict-validation", "safe-output"),
        )
        return

    yield "settle the CLI case", replace(state, terminal=True)


def json_flags_are_removed_and_machine_mode_requires_flag_or_exact_env_one(state: CliState) -> bool:
    if not state.terminal or state.case not in {"json-flag-middle", "json-env-one", "json-env-zero"}:
        return True
    if "--json" in state.filtered_args:
        return False
    expected = "json" if state.case in {"json-flag-middle", "json-env-one"} else "human"
    return state.mode == expected


def unknown_command_flags_are_rejected_before_dispatch(state: CliState) -> bool:
    if not state.terminal or state.case != "unknown-flag":
        return True
    return state.outcome == "error" and state.reason == "unknown_flag" and not state.dispatch_attempted


def repeated_cap_flags_accumulate_in_order(state: CliState) -> bool:
    if not state.terminal or state.case != "repeated-cap":
        return True
    return _flag_value(state.flags, "cap") == "one,two"


def boolean_flags_do_not_swallow_the_following_long_flag(state: CliState) -> bool:
    if not state.terminal or state.case != "boolean-no-swallow":
        return True
    return _flag_value(state.flags, "no-browser") == "true" and _flag_value(state.flags, "hub") == "https://hub.example"


def unsafe_error_reasons_collapse_to_command_failed_while_safe_codes_survive(state: CliState) -> bool:
    if not state.terminal or state.case not in {"safe-error", "unsafe-error"}:
        return True
    if state.case == "safe-error":
        return state.reason == "invalid_join_wait"
    return state.reason == "command_failed" and "token" not in state.output and "PRIVATE" not in state.output


def join_wait_and_poll_are_strict_decimal_bounded_safe_integers(state: CliState) -> bool:
    numeric = {"join-valid-numbers", "join-decimal-wait", "join-negative-wait", "join-overflow-poll"}
    if not state.terminal or state.case not in numeric:
        return True
    if state.case == "join-valid-numbers":
        return state.outcome == "validated"
    return state.outcome == "error" and state.reason in {"invalid_join_wait", "invalid_join_poll"}


def hub_origins_are_bare_http_or_https_without_credentials_path_query_or_fragment(state: CliState) -> bool:
    hubs = {"hub-valid", "hub-credentials", "hub-path", "hub-query", "hub-ftp"}
    if not state.terminal or state.case not in hubs:
        return True
    if state.case == "hub-valid":
        return state.outcome == "validated" and state.hub_origin == "https://hub.example"
    return state.outcome == "error" and state.reason == "invalid_hub_origin"


def invite_tokens_use_only_the_bounded_url_safe_alphabet(state: CliState) -> bool:
    invites = {"invite-bare-valid", "invite-query-valid", "invite-control", "invite-long"}
    if not state.terminal or state.case not in invites:
        return True
    if state.case in {"invite-bare-valid", "invite-query-valid"}:
        return state.outcome == "validated" and bool(INVITE_TOKEN_RE.fullmatch(state.invite_token))
    return state.outcome == "error" and state.reason == "invalid_invite_url"


def join_output_never_echoes_keys_signatures_tokens_or_response_bodies(state: CliState) -> bool:
    if not state.terminal or state.case not in {"join-success-output", "join-failure-output"}:
        return True
    forbidden = ("mhp_secret", "0xdeadbeef", "0xsig", "PRIVATE KEY", "echoed agent_token")
    return not any(item in state.output for item in forbidden)


def machine_mode_usage_errors_are_structured_without_human_help_or_raw_detail(state: CliState) -> bool:
    if not state.terminal or state.case != "unknown-command-json":
        return True
    return (
        state.mode == "json"
        and state.output == '{"ok":false,"reason":"unknown_command","command":"wat"}'
        and "Parlor mapr 命令行" not in state.output
    )


def fmt_cli(state: CliState) -> str:
    return f"cli[{state.case}, mode={state.mode}, outcome={state.outcome}, reason={state.reason or '-'}]"


def _check(invariant: str, predicate, mutation: CliMutation = "none"):
    return bfs_check(
        model=CLI_MODEL if mutation == "none" else f"{CLI_MODEL}/{mutation}",
        invariant=invariant,
        initial=CLI_INITIAL,
        successors=lambda state: cli_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("json flags are removed and machine mode requires flag or exact env one", json_flags_are_removed_and_machine_mode_requires_flag_or_exact_env_one),
    ("unknown command flags are rejected before dispatch", unknown_command_flags_are_rejected_before_dispatch),
    ("repeated cap flags accumulate in order", repeated_cap_flags_accumulate_in_order),
    ("boolean flags do not swallow the following long flag", boolean_flags_do_not_swallow_the_following_long_flag),
    ("unsafe error reasons collapse to command failed while safe codes survive", unsafe_error_reasons_collapse_to_command_failed_while_safe_codes_survive),
    ("join wait and poll are strict decimal bounded safe integers", join_wait_and_poll_are_strict_decimal_bounded_safe_integers),
    ("hub origins are bare http or https without credentials path query or fragment", hub_origins_are_bare_http_or_https_without_credentials_path_query_or_fragment),
    ("invite tokens use only the bounded url safe alphabet", invite_tokens_use_only_the_bounded_url_safe_alphabet),
    ("join output never echoes keys signatures tokens or response bodies", join_output_never_echoes_keys_signatures_tokens_or_response_bodies),
    ("machine mode usage errors are structured without human help or raw detail", machine_mode_usage_errors_are_structured_without_human_help_or_raw_detail),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_cli, "proved") for name, predicate in SPECS]

    variants = (
        ("keep-json-flag", "mutation leaving json flags in argv corrupts command parsing", json_flags_are_removed_and_machine_mode_requires_flag_or_exact_env_one),
        ("loose-env-json", "mutation treating any MAPR_JSON value as true breaks exact machine-mode selection", json_flags_are_removed_and_machine_mode_requires_flag_or_exact_env_one),
        ("allow-unknown-flag", "mutation allowing unknown flags dispatches unintended command behavior", unknown_command_flags_are_rejected_before_dispatch),
        ("overwrite-cap", "mutation overwriting repeated capability flags drops earlier least-privilege requests", repeated_cap_flags_accumulate_in_order),
        ("swallow-next-flag", "mutation swallowing the next flag as a boolean value loses command input", boolean_flags_do_not_swallow_the_following_long_flag),
        ("echo-unsafe-error", "mutation echoing unsafe errors leaks attacker-controlled text", unsafe_error_reasons_collapse_to_command_failed_while_safe_codes_survive),
        ("lenient-integer", "mutation accepting lenient numbers bypasses wait and poll bounds", join_wait_and_poll_are_strict_decimal_bounded_safe_integers),
        ("lenient-hub-origin", "mutation accepting credentialed or path-bearing hub origins widens the network boundary", hub_origins_are_bare_http_or_https_without_credentials_path_query_or_fragment),
        ("lenient-invite-token", "mutation accepting malformed invite tokens breaks the canonical capability shape", invite_tokens_use_only_the_bounded_url_safe_alphabet),
        ("echo-join-secrets", "mutation echoing join secrets or response bodies discloses credentials", join_output_never_echoes_keys_signatures_tokens_or_response_bodies),
    )
    return [(_check(invariant, predicate, mutation), fmt_cli, "counterexample") for mutation, invariant, predicate in variants]
