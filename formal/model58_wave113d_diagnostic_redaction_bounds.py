"""Model 58 — Wave 113D diagnostic redaction and log-path boundaries.

Grounding in Wave 113D on origin/main:

- ``workers/xmtp-member/src/diagnostics.ts`` redacts PEM blocks, sensitive
  environment values (longest first), bearer/JWT/key/provider token shapes,
  credential assignments, and the user's home path before writing diagnostics.
- Structured diagnostic values replace sensitive keys with ``[redacted]``,
  cap strings to the trailing 1200 characters, cap arrays/objects in breadth,
  and replace values deeper than depth three with ``[truncated]``.
- ``appendDiagnosticEvent`` redacts every field before the bounded JSONL
  append, and ``diagnosticLogPath`` returns a path only when
  ``MAPR_DIAGNOSTIC_LOG`` is explicitly set.

Finite scope: representative secret shapes cover every regex family in the
production implementation.  String lengths use the production 1200-character
ceiling exactly; nested structures are finite witnesses at one beyond each
breadth/depth ceiling.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

DIAG_MODEL = "wave113d-diagnostic-redaction-depth-cap-explicit-path-boundary"

DiagMutation = Literal[
    "none",
    "miss-pem",
    "miss-env-secret",
    "miss-token-shapes",
    "miss-assignment",
    "miss-home",
    "miss-sensitive-key",
    "no-field-cap",
    "no-depth-cap",
    "write-before-redaction",
    "implicit-home-log",
]

MAX_FIELD_CHARS = 1200
HOME = "/home/alice"
ENV_SECRET_LONG = "abcdefXYZ"
ENV_SECRET_SHORT = "abcdef"

DIAG_CASES = (
    "pem-terminated",
    "pem-unterminated",
    "env-overlap",
    "token-shapes",
    "assignments",
    "home-path",
    "object-sensitive",
    "long-string",
    "deep-structure",
    "write-jsonl",
    "path-implicit",
    "path-explicit",
)


@dataclass(frozen=True)
class DiagnosticState:
    case: str
    phase: int = 0
    terminal: bool = False
    output: str = ""
    structure_depth: int = 0
    array_items: int = 0
    object_keys: int = 0
    sensitive_key_leak: bool = False
    truncation_markers: int = 0
    log_path: str = ""
    append_attempted: bool = False
    events: tuple[str, ...] = ()


DIAG_INITIAL = tuple(DiagnosticState(case) for case in DIAG_CASES)


def _input_for(case: str) -> str:
    if case == "pem-terminated":
        return "-----BEGIN " + "PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----"
    if case == "pem-unterminated":
        return "prefix -----BEGIN RSA " + "PRIVATE KEY-----\nsecret-without-end"
    if case == "env-overlap":
        return f"use {ENV_SECRET_LONG} and {ENV_SECRET_SHORT}"
    if case == "token-shapes":
        provider_token = "github_pat_" + "abcdefghijklmnop"
        aws_token = "AKIA" + "ABCDEFGHIJKLMNOP"
        return (
            "Bearer abcdefgh123456 eyJabcdefghij.abcdefghij.abcdefghij "
            "0x" + "a" * 64 + f" {provider_token} {aws_token} ya29.abcdefghijkl"
        )
    if case == "assignments":
        return "api_key=first secret: second password=third authorization fourth"
    if case == "home-path":
        return f"{HOME}/seat/error.log"
    if case == "long-string":
        return "x" * 1300
    if case == "write-jsonl":
        return f"failure api_key=first token {ENV_SECRET_LONG} at {HOME}/seat"
    return ""


def _redact_text(text: str, mutation: DiagMutation) -> str:
    out = text
    if mutation != "miss-pem":
        out = re.sub(r"-----BEGIN [A-Z0-9_ -]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9_ -]*PRIVATE KEY-----|$)", "[redacted-private-key-pem]", out, flags=re.I)
    if mutation != "miss-env-secret":
        for secret in sorted((ENV_SECRET_LONG, ENV_SECRET_SHORT), key=len, reverse=True):
            out = out.replace(secret, "[redacted-env]")
    if mutation != "miss-token-shapes":
        out = re.sub(r"Bearer\s+[A-Za-z0-9._~+/=-]{6,}", "Bearer [redacted]", out, flags=re.I)
        out = re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[redacted-jwt]", out)
        out = re.sub(r"\b0x[0-9a-fA-F]{64}\b", "0x[redacted-private-key]", out)
        out = re.sub(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b", "[redacted-github-token]", out)
        out = re.sub(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "[redacted-aws-access-key]", out)
        out = re.sub(r"\bya29\.[A-Za-z0-9_-]{8,}", "[redacted-google-token]", out)
    if mutation != "miss-assignment":
        out = re.sub(
            r"\b((?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passwd|secret|credential|authorization|token)\s*[:=]\s*)([^\s,;&]+)",
            r"\1[redacted]",
            out,
            flags=re.I,
        )
    if mutation != "miss-home":
        out = out.replace(HOME, "~")
    if mutation != "no-field-cap":
        out = out[-MAX_FIELD_CHARS:]
    return out


def diagnostic_steps(state: DiagnosticState, mutation: DiagMutation) -> Iterable[tuple[str, DiagnosticState]]:
    if state.terminal:
        return

    if state.phase == 0:
        if state.case in {"path-implicit", "path-explicit"}:
            if state.case == "path-explicit":
                path = "/tmp/mapr-explicit-diagnostics.jsonl"
            elif mutation == "implicit-home-log":
                path = f"{HOME}/.mapr/diagnostics.jsonl"
            else:
                path = ""
            yield "resolve the diagnostic path only from the explicit environment variable", replace(
                state,
                phase=1,
                log_path=path,
                events=state.events + ("diagnostic-path-resolution",),
            )
            return

        raw = _input_for(state.case)
        redacted = raw if mutation == "write-before-redaction" else _redact_text(raw, mutation)
        events = state.events
        if mutation == "write-before-redaction":
            events += ("mutation-write-before-redaction",)
        else:
            events += ("redact-before-write",)

        depth = 0
        items = 0
        keys = 0
        sensitive_leak = False
        markers = 0
        output = redacted
        append = state.case == "write-jsonl"
        if state.case == "object-sensitive":
            sensitive_leak = mutation == "miss-sensitive-key"
            output = '{"token":"secret-value"}' if sensitive_leak else '{"token":"[redacted]"}'
            depth = 1
            keys = 1
        elif state.case == "deep-structure":
            if mutation == "no-depth-cap":
                depth, items, keys, markers = 4, 25, 45, 0
                output = "deep-unbounded"
            else:
                depth, items, keys, markers = 3, 20, 40, 3
                output = "bounded-[truncated]"
        elif state.case == "write-jsonl":
            events += ("append-jsonl-bounded",)

        yield "redact and bound one diagnostic record before any durable append", replace(
            state,
            phase=1,
            output=output,
            structure_depth=depth,
            array_items=items,
            object_keys=keys,
            sensitive_key_leak=sensitive_leak,
            truncation_markers=markers,
            append_attempted=append,
            events=events,
        )
        return

    yield "settle the diagnostic boundary case", replace(state, terminal=True)


def pem_blocks_are_redacted_even_when_unterminated(state: DiagnosticState) -> bool:
    if not state.terminal or state.case not in {"pem-terminated", "pem-unterminated"}:
        return True
    return "PRIVATE KEY" not in state.output and "secret" not in state.output and "[redacted-private-key-pem]" in state.output


def sensitive_environment_values_are_redacted_longest_first(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "env-overlap":
        return True
    return ENV_SECRET_LONG not in state.output and ENV_SECRET_SHORT not in state.output and state.output.count("[redacted-env]") == 2


def bearer_jwt_private_key_and_provider_token_shapes_are_redacted(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "token-shapes":
        return True
    forbidden = (
        "abcdefgh123456",
        "eyJabcdefghij",
        "0x" + "a" * 64,
        "github_pat_" + "abcdefghijklmnop",
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "ya29.abcdefghijkl",
    )
    return not any(item in state.output for item in forbidden)


def credential_assignment_values_are_redacted_without_erasing_field_names(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "assignments":
        return True
    return "api_key=[redacted]" in state.output and "secret: [redacted]" in state.output and "first" not in state.output and "second" not in state.output


def home_paths_collapse_to_tilde_in_diagnostic_text(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "home-path":
        return True
    return HOME not in state.output and state.output.startswith("~/")


def sensitive_object_keys_never_reveal_nested_values(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "object-sensitive":
        return True
    return not state.sensitive_key_leak and "secret-value" not in state.output and "[redacted]" in state.output


def diagnostic_strings_are_tail_capped_at_twelve_hundred_characters(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "long-string":
        return True
    return len(state.output) <= MAX_FIELD_CHARS and state.output == "x" * MAX_FIELD_CHARS


def diagnostic_structures_are_breadth_and_depth_bounded_with_truncation_markers(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "deep-structure":
        return True
    return state.structure_depth <= 3 and state.array_items <= 20 and state.object_keys <= 40 and state.truncation_markers >= 1


def jsonl_diagnostics_are_redacted_before_the_bounded_append(state: DiagnosticState) -> bool:
    if not state.terminal or state.case != "write-jsonl":
        return True
    forbidden = ("first", ENV_SECRET_LONG, HOME)
    return (
        state.append_attempted
        and "redact-before-write" in state.events
        and "append-jsonl-bounded" in state.events
        and state.events.index("redact-before-write") < state.events.index("append-jsonl-bounded")
        and not any(item in state.output for item in forbidden)
    )


def diagnostic_log_path_is_only_the_explicitly_configured_path(state: DiagnosticState) -> bool:
    if not state.terminal or state.case not in {"path-implicit", "path-explicit"}:
        return True
    if state.case == "path-implicit":
        return state.log_path == ""
    return state.log_path == "/tmp/mapr-explicit-diagnostics.jsonl"


def fmt_diagnostic(state: DiagnosticState) -> str:
    return f"diagnostic[{state.case}, outlen={len(state.output)}, path={state.log_path or '-'}, append={state.append_attempted}]"


def _check(invariant: str, predicate, mutation: DiagMutation = "none"):
    return bfs_check(
        model=DIAG_MODEL if mutation == "none" else f"{DIAG_MODEL}/{mutation}",
        invariant=invariant,
        initial=DIAG_INITIAL,
        successors=lambda state: diagnostic_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("pem blocks are redacted even when unterminated", pem_blocks_are_redacted_even_when_unterminated),
    ("sensitive environment values are redacted longest first", sensitive_environment_values_are_redacted_longest_first),
    ("bearer jwt private key and provider token shapes are redacted", bearer_jwt_private_key_and_provider_token_shapes_are_redacted),
    ("credential assignment values are redacted without erasing field names", credential_assignment_values_are_redacted_without_erasing_field_names),
    ("home paths collapse to tilde in diagnostic text", home_paths_collapse_to_tilde_in_diagnostic_text),
    ("sensitive object keys never reveal nested values", sensitive_object_keys_never_reveal_nested_values),
    ("diagnostic strings are tail capped at twelve hundred characters", diagnostic_strings_are_tail_capped_at_twelve_hundred_characters),
    ("diagnostic structures are breadth and depth bounded with truncation markers", diagnostic_structures_are_breadth_and_depth_bounded_with_truncation_markers),
    ("jsonl diagnostics are redacted before the bounded append", jsonl_diagnostics_are_redacted_before_the_bounded_append),
    ("diagnostic log path is only the explicitly configured path", diagnostic_log_path_is_only_the_explicitly_configured_path),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_diagnostic, "proved") for name, predicate in SPECS]

    variants = (
        ("miss-pem", "mutation missing PEM redaction leaks private keys", pem_blocks_are_redacted_even_when_unterminated),
        ("miss-env-secret", "mutation missing environment redaction leaks configured secrets", sensitive_environment_values_are_redacted_longest_first),
        ("miss-token-shapes", "mutation missing token regexes leaks bearer keys and provider credentials", bearer_jwt_private_key_and_provider_token_shapes_are_redacted),
        ("miss-assignment", "mutation missing assignment redaction leaks credential values", credential_assignment_values_are_redacted_without_erasing_field_names),
        ("miss-home", "mutation missing home redaction discloses user path layout", home_paths_collapse_to_tilde_in_diagnostic_text),
        ("miss-sensitive-key", "mutation missing sensitive object keys leaks nested credential values", sensitive_object_keys_never_reveal_nested_values),
        ("no-field-cap", "mutation removing the field cap expands diagnostic disclosure without bound", diagnostic_strings_are_tail_capped_at_twelve_hundred_characters),
        ("no-depth-cap", "mutation removing depth and breadth caps expands nested diagnostic disclosure", diagnostic_structures_are_breadth_and_depth_bounded_with_truncation_markers),
        ("write-before-redaction", "mutation writing before redaction persists plaintext secrets", jsonl_diagnostics_are_redacted_before_the_bounded_append),
        ("implicit-home-log", "mutation deriving an implicit home diagnostic path writes outside the explicit boundary", diagnostic_log_path_is_only_the_explicitly_configured_path),
    )
    return [(_check(invariant, predicate, mutation), fmt_diagnostic, "counterexample") for mutation, invariant, predicate in variants]
