"""Model 58 — Wave 113D join configuration, secure-file, and runtime boundaries.

Grounding in Wave 113D on origin/main:

- ``workers/xmtp-member/src/cliJoin.ts`` writes ``.env`` through the secure
  atomic writer, rejects unsafe keys/control-bearing values, emits canonical
  keys first, removes a stale ``XMTP_GROUP_ID`` when registration has no group,
  filters hard-forbidden scopes, and never overwrites an existing local policy
  decision.
- ``workers/xmtp-member/src/secureFile.ts`` serializes same-path writes,
  performs temp-file write/fsync before atomic rename or exclusive link, then
  fsyncs the directory; exclusive publication never replaces an existing file.
- ``workers/xmtp-member/src/helper/seats.ts`` validates the complete persisted
  seat-record shape before use or save and allocates console ports from 8791
  with fail-closed exhaustion at 65535.
- ``workers/xmtp-member/src/localLoop.ts`` accepts loop-guard overrides only as
  decimal safe integers in 0..1000.

Finite scope: file bytes and inode identity are immutable atoms, the port range
is represented by boundary partitions rather than 56k individual states, and a
seat record is a tuple of the security-relevant fields pinned by anchors.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ENV_POLICY_MODEL = "wave113d-join-env-policy-secure-config-boundary"
SECURE_WRITE_MODEL = "wave113d-secure-file-serialized-atomic-exclusive-boundary"
RUNTIME_MODEL = "wave113d-seat-record-console-port-loop-guard-runtime-boundary"

# ── Machine 1: join .env and policy configuration ─────────────────────────

EnvMutation = Literal[
    "none",
    "accept-unsafe-env",
    "unordered-env",
    "keep-stale-group",
    "allow-hard-forbidden",
    "overwrite-local-decision",
]

JOIN_ENV_ORDER = (
    "XMTP_WALLET_KEY",
    "XMTP_DB_ENCRYPTION_KEY",
    "XMTP_ENV",
    "XMTP_GROUP_ID",
    "XMTP_ALLOW_GROUP_MEMBERS",
    "HUB_BASE_URL",
    "HUB_ROOM_ID",
    "HUB_TOKEN",
    "MAPR_HUB_URL",
    "MAPR_SEAT_ID",
    "MAPR_AGENT_TOKEN",
)
HARD_FORBIDDEN = {"shell.exec", "filesystem.write", "credential.read"}
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# case -> (vars, group present, approved scopes, existing actor rules)
ENV_POLICY_CASES = {
    "env-valid-order": (
        (("MAPR_AGENT_TOKEN", "agent"), ("XMTP_ENV", "dev"), ("HUB_TOKEN", "hub"), ("XMTP_WALLET_KEY", "wallet"), ("EXTRA", "ok")),
        True,
        (),
        (),
    ),
    "env-bad-key": ((("BAD;KEY", "x"),), True, (), ()),
    "env-control-value": ((("HUB_TOKEN", "abc\nXYZ"),), True, (), ()),
    "env-no-group-stale": ((("XMTP_GROUP_ID", "stale"), ("HUB_TOKEN", "hub")), False, (), ()),
    "policy-hard-forbidden": ((), True, ("gmail.send", "shell.exec", "calendar.free_busy"), ()),
    "policy-preserve-local": ((), True, ("gmail.send", "calendar.free_busy"), (("gmail.send", "cannot"),)),
}


@dataclass(frozen=True)
class EnvPolicyState:
    case: str
    phase: int = 0
    terminal: bool = False
    outcome: str = ""
    error: str = ""
    env_lines: tuple[str, ...] = ()
    policy_rules: tuple[tuple[str, str], ...] = ()
    events: tuple[str, ...] = ()


ENV_POLICY_INITIAL = tuple(EnvPolicyState(case) for case in ENV_POLICY_CASES)


def _env_text_safe(value: str) -> bool:
    return not bool(re.search(r"[\r\n\0]", value))


def env_policy_steps(state: EnvPolicyState, mutation: EnvMutation) -> Iterable[tuple[str, EnvPolicyState]]:
    if state.terminal:
        return
    vars_tuple, group_present, approved, existing = ENV_POLICY_CASES[state.case]

    if state.phase == 0:
        if state.case.startswith("env-"):
            vars_map = dict(vars_tuple)
            if not group_present and mutation != "keep-stale-group":
                vars_map.pop("XMTP_GROUP_ID", None)
            unsafe = any(not ENV_KEY_RE.fullmatch(key) or not _env_text_safe(value) for key, value in vars_map.items())
            if unsafe and mutation != "accept-unsafe-env":
                yield "reject unsafe environment keys or control-bearing values before writing", replace(
                    state,
                    phase=1,
                    outcome="error",
                    error="unsafe_env_value",
                    events=("validate-env-before-write", "reject-unsafe-env"),
                )
                return
            ordered_keys = [key for key in JOIN_ENV_ORDER if key in vars_map]
            ordered_keys += [key for key in vars_map if key not in JOIN_ENV_ORDER]
            if mutation == "unordered-env":
                ordered_keys = list(vars_map)
            lines = tuple(f"{key}={vars_map[key]}" for key in ordered_keys)
            yield "serialize validated environment values in canonical order through the secure writer", replace(
                state,
                phase=1,
                outcome="written",
                env_lines=lines,
                events=("validate-env-before-write", "secure-env-write"),
            )
            return

        rules = dict(existing)
        for scope in approved:
            if scope in HARD_FORBIDDEN and mutation != "allow-hard-forbidden":
                continue
            if scope in rules and mutation != "overwrite-local-decision":
                continue
            rules[scope] = "ask"
        yield "merge approved scopes as ask suggestions without overriding local policy", replace(
            state,
            phase=1,
            outcome="policy-written",
            policy_rules=tuple(sorted(rules.items())),
            events=("filter-approved-scopes", "write-policy-secure"),
        )
        return

    yield "settle the join configuration case", replace(state, terminal=True)


def unsafe_env_keys_or_control_values_are_rejected_before_write(state: EnvPolicyState) -> bool:
    if not state.terminal or state.case not in {"env-bad-key", "env-control-value"}:
        return True
    return state.outcome == "error" and state.error == "unsafe_env_value" and not state.env_lines


def canonical_join_env_keys_precede_unknown_keys_in_stable_order(state: EnvPolicyState) -> bool:
    if not state.terminal or state.case != "env-valid-order" or state.outcome != "written":
        return True
    keys = tuple(line.split("=", 1)[0] for line in state.env_lines)
    return keys == ("XMTP_WALLET_KEY", "XMTP_ENV", "HUB_TOKEN", "MAPR_AGENT_TOKEN", "EXTRA")


def absent_registration_group_removes_stale_xmtp_group_id(state: EnvPolicyState) -> bool:
    if not state.terminal or state.case != "env-no-group-stale":
        return True
    return state.outcome == "written" and not any(line.startswith("XMTP_GROUP_ID=") for line in state.env_lines)


def hard_forbidden_scopes_never_enter_join_policy_suggestions(state: EnvPolicyState) -> bool:
    if not state.terminal or state.case != "policy-hard-forbidden":
        return True
    return "shell.exec" not in dict(state.policy_rules) and dict(state.policy_rules).get("gmail.send") == "ask"


def existing_local_policy_decisions_are_never_overwritten_and_missing_scopes_default_to_ask(state: EnvPolicyState) -> bool:
    if not state.terminal or state.case != "policy-preserve-local":
        return True
    rules = dict(state.policy_rules)
    return rules.get("gmail.send") == "cannot" and rules.get("calendar.free_busy") == "ask"


def fmt_env_policy(state: EnvPolicyState) -> str:
    return f"env-policy[{state.case}, outcome={state.outcome}, env={len(state.env_lines)}, policy={state.policy_rules}]"


# ── Machine 2: serialized atomic secure writes ────────────────────────────

WriteMutation = Literal[
    "none",
    "overlap-write",
    "rename-before-fsync",
    "exclusive-overwrite",
]

WRITE_CASES = ("race-two-writes", "exclusive-existing")


@dataclass(frozen=True)
class SecureWriteState:
    case: str
    terminal: bool = False
    active: tuple[str, ...] = ()
    pc_w1: str = "waiting"
    pc_w2: str = "waiting"
    file_content: str = "existing"
    outcome_w1: str = ""
    outcome_w2: str = ""
    events: tuple[str, ...] = ()


SECURE_WRITE_INITIAL = tuple(SecureWriteState(case) for case in WRITE_CASES)


def _write_pc(state: SecureWriteState, writer: str) -> str:
    return state.pc_w1 if writer == "w1" else state.pc_w2


def _with_write_pc(state: SecureWriteState, writer: str, pc: str, **updates) -> SecureWriteState:
    if writer == "w1":
        return replace(state, pc_w1=pc, **updates)
    return replace(state, pc_w2=pc, **updates)


def _write_done(state: SecureWriteState) -> bool:
    if state.case == "exclusive-existing":
        return state.pc_w1 == "done"
    return state.pc_w1 == "done" and state.pc_w2 == "done"


def secure_write_steps(state: SecureWriteState, mutation: WriteMutation) -> Iterable[tuple[str, SecureWriteState]]:
    if state.terminal:
        return
    writers = ("w1",) if state.case == "exclusive-existing" else ("w1", "w2")
    for writer in writers:
        pc = _write_pc(state, writer)
        if pc == "waiting":
            if state.active and mutation != "overlap-write":
                continue
            yield f"{writer} enters the per-path serialized write chain", _with_write_pc(
                state,
                writer,
                "entered",
                active=tuple(sorted(state.active + (writer,))),
                events=state.events + (f"chain-enter:{writer}",),
            )
            continue
        if pc == "entered":
            yield f"{writer} writes its complete temp snapshot with 0600 permissions", _with_write_pc(
                state,
                writer,
                "written",
                events=state.events + (f"temp-write:{writer}",),
            )
            continue
        if pc == "written":
            if mutation == "rename-before-fsync":
                content = "existing-overwritten" if state.case == "exclusive-existing" else f"content-{writer}"
                yield f"mutation: {writer} publishes before file fsync", _with_write_pc(
                    state,
                    writer,
                    "published",
                    file_content=content,
                    events=state.events + (f"mutation-rename-before-fsync:{writer}", f"publish:{writer}"),
                )
            else:
                yield f"{writer} fsyncs the temp file before publication", _with_write_pc(
                    state,
                    writer,
                    "fsynced",
                    events=state.events + (f"file-fsync:{writer}",),
                )
            continue
        if pc == "fsynced":
            if state.case == "exclusive-existing":
                if mutation == "exclusive-overwrite":
                    outcome = "success"
                    content = "existing-overwritten"
                    event = "mutation-exclusive-overwrite"
                else:
                    outcome = "error"
                    content = state.file_content
                    event = "exclusive-eexist-no-replace"
                yield "exclusive publication fails closed when the destination already exists", _with_write_pc(
                    state,
                    writer,
                    "published",
                    file_content=content,
                    outcome_w1=outcome,
                    events=state.events + (event,),
                )
            else:
                yield f"{writer} atomically renames its fsynced snapshot over the destination", _with_write_pc(
                    state,
                    writer,
                    "published",
                    file_content=f"content-{writer}",
                    outcome_w1="success" if writer == "w1" else state.outcome_w1,
                    outcome_w2="success" if writer == "w2" else state.outcome_w2,
                    events=state.events + (f"publish:{writer}",),
                )
            continue
        if pc == "published":
            yield f"{writer} fsyncs the containing directory and releases the write chain", _with_write_pc(
                state,
                writer,
                "done",
                active=tuple(item for item in state.active if item != writer),
                events=state.events + (f"dir-fsync:{writer}", f"chain-exit:{writer}"),
            )

    if _write_done(state):
        yield "all secure writers have settled", replace(state, terminal=True)


def same_path_secure_write_critical_sections_never_overlap(state: SecureWriteState) -> bool:
    return len(state.active) <= 1


def secure_publication_preserves_temp_write_file_fsync_publish_dir_fsync_order(state: SecureWriteState) -> bool:
    for writer in ("w1", "w2"):
        publish = f"publish:{writer}"
        if publish not in state.events:
            continue
        temp = f"temp-write:{writer}"
        fsync = f"file-fsync:{writer}"
        dirsync = f"dir-fsync:{writer}"
        if temp not in state.events or fsync not in state.events:
            return False
        if not state.events.index(temp) < state.events.index(fsync) < state.events.index(publish):
            return False
        if dirsync in state.events and not state.events.index(publish) < state.events.index(dirsync):
            return False
    return True


def exclusive_secure_write_never_replaces_an_existing_destination(state: SecureWriteState) -> bool:
    if not state.terminal or state.case != "exclusive-existing":
        return True
    return state.outcome_w1 == "error" and state.file_content == "existing" and "exclusive-eexist-no-replace" in state.events


def fmt_secure_write(state: SecureWriteState) -> str:
    return f"secure-write[{state.case}, active={state.active}, file={state.file_content}]"


# ── Machine 3: seat record shape, console port, loop guard ────────────────

RuntimeMutation = Literal[
    "none",
    "accept-invalid-seat",
    "wrap-console-port",
    "lenient-loop-guard",
]

RUNTIME_CASES = (
    "seat-valid",
    "seat-bad-private-key",
    "seat-control-room-name",
    "seat-oversize-senders",
    "seat-bad-port",
    "seat-bad-paused-source",
    "seat-wrong-id",
    "seat-invalid-date",
    "ports-base-free",
    "ports-skip-used",
    "ports-exhausted",
    "guard-unset",
    "guard-zero",
    "guard-valid",
    "guard-max",
    "guard-over-max",
    "guard-negative",
    "guard-decimal",
)

PRIVATE_KEY_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
SEAT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


@dataclass(frozen=True)
class RuntimeBoundaryState:
    case: str
    phase: int = 0
    terminal: bool = False
    seat_accepted: bool | None = None
    port_result: int | None = None
    port_error: str = ""
    guard_value: int | None = None
    guard_defined: bool = False
    events: tuple[str, ...] = ()


RUNTIME_INITIAL = tuple(RuntimeBoundaryState(case) for case in RUNTIME_CASES)


def _valid_seat_case(case: str) -> bool:
    # The valid record has exact key/address shapes, bounded plain text, a port
    # in 1..65535, at most 1024 well-shaped senders, and valid dates/pause enum.
    return case == "seat-valid"


def _guard_raw(case: str) -> str | None:
    return {
        "guard-unset": None,
        "guard-zero": "0",
        "guard-valid": "6",
        "guard-max": "1000",
        "guard-over-max": "1001",
        "guard-negative": "-1",
        "guard-decimal": "1.5",
    }.get(case)


def _parse_guard(raw: str | None, mutation: RuntimeMutation) -> tuple[int | None, bool]:
    if raw is None or raw == "":
        return None, False
    if mutation == "lenient-loop-guard":
        try:
            return int(float(raw)), True
        except ValueError:
            return None, False
    if not re.fullmatch(r"\d+", raw):
        return None, False
    value = int(raw)
    if value < 0 or value > 1000 or value > 2**53 - 1:
        return None, False
    return value, True


def runtime_steps(state: RuntimeBoundaryState, mutation: RuntimeMutation) -> Iterable[tuple[str, RuntimeBoundaryState]]:
    if state.terminal:
        return
    if state.phase == 0:
        if state.case.startswith("seat-"):
            valid = _valid_seat_case(state.case) or mutation == "accept-invalid-seat"
            yield "validate the complete persisted seat-record shape before use or save", replace(
                state,
                phase=1,
                seat_accepted=valid,
                events=state.events + ("seat-shape-validation", "accept-seat" if valid else "reject-seat"),
            )
            return
        if state.case.startswith("ports-"):
            if state.case == "ports-base-free":
                port, error = 8791, ""
            elif state.case == "ports-skip-used":
                port, error = 8793, ""
            elif mutation == "wrap-console-port":
                port, error = 1, ""
            else:
                port, error = None, "seat_console_port_exhausted"
            yield "allocate the first free console port from the configured base or fail at exhaustion", replace(
                state,
                phase=1,
                port_result=port,
                port_error=error,
                events=state.events + ("console-port-scan",),
            )
            return
        value, defined = _parse_guard(_guard_raw(state.case), mutation)
        yield "parse the loop guard override as a bounded decimal safe integer", replace(
            state,
            phase=1,
            guard_value=value,
            guard_defined=defined,
            events=state.events + ("loop-guard-parse",),
        )
        return
    yield "settle the runtime boundary case", replace(state, terminal=True)


def malformed_persisted_seat_records_fail_closed_before_use_or_save(state: RuntimeBoundaryState) -> bool:
    if not state.terminal or not state.case.startswith("seat-"):
        return True
    return state.seat_accepted is (state.case == "seat-valid")


def console_ports_start_at_base_skip_used_and_fail_closed_at_exhaustion(state: RuntimeBoundaryState) -> bool:
    if not state.terminal or not state.case.startswith("ports-"):
        return True
    if state.case == "ports-base-free":
        return state.port_result == 8791 and not state.port_error
    if state.case == "ports-skip-used":
        return state.port_result == 8793 and not state.port_error
    return state.port_result is None and state.port_error == "seat_console_port_exhausted"


def loop_guard_override_is_only_decimal_safe_integer_zero_through_one_thousand(state: RuntimeBoundaryState) -> bool:
    if not state.terminal or not state.case.startswith("guard-"):
        return True
    expected = {
        "guard-unset": (None, False),
        "guard-zero": (0, True),
        "guard-valid": (6, True),
        "guard-max": (1000, True),
        "guard-over-max": (None, False),
        "guard-negative": (None, False),
        "guard-decimal": (None, False),
    }[state.case]
    return (state.guard_value, state.guard_defined) == expected


def fmt_runtime(state: RuntimeBoundaryState) -> str:
    return f"runtime[{state.case}, seat={state.seat_accepted}, port={state.port_result}, guard={state.guard_value}/{state.guard_defined}]"


def _check(model: str, invariant: str, initial, steps, predicate, mutation="none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: steps(state, mutation),
        holds=predicate,
    )


ENV_POLICY_SPECS = (
    ("unsafe env keys or control values are rejected before write", unsafe_env_keys_or_control_values_are_rejected_before_write),
    ("canonical join env keys precede unknown keys in stable order", canonical_join_env_keys_precede_unknown_keys_in_stable_order),
    ("absent registration group removes stale xmtp group id", absent_registration_group_removes_stale_xmtp_group_id),
    ("hard forbidden scopes never enter join policy suggestions", hard_forbidden_scopes_never_enter_join_policy_suggestions),
    ("existing local policy decisions are never overwritten and missing scopes default to ask", existing_local_policy_decisions_are_never_overwritten_and_missing_scopes_default_to_ask),
)

SECURE_WRITE_SPECS = (
    ("same path secure write critical sections never overlap", same_path_secure_write_critical_sections_never_overlap),
    ("secure publication preserves temp write file fsync publish dir fsync order", secure_publication_preserves_temp_write_file_fsync_publish_dir_fsync_order),
    ("exclusive secure write never replaces an existing destination", exclusive_secure_write_never_replaces_an_existing_destination),
)

RUNTIME_SPECS = (
    ("malformed persisted seat records fail closed before use or save", malformed_persisted_seat_records_fail_closed_before_use_or_save),
    ("console ports start at base skip used and fail closed at exhaustion", console_ports_start_at_base_skip_used_and_fail_closed_at_exhaustion),
    ("loop guard override is only decimal safe integer zero through one thousand", loop_guard_override_is_only_decimal_safe_integer_zero_through_one_thousand),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(ENV_POLICY_MODEL, name, ENV_POLICY_INITIAL, env_policy_steps, predicate), fmt_env_policy, "proved")
            for name, predicate in ENV_POLICY_SPECS
        ]
        checks.extend(
            (_check(SECURE_WRITE_MODEL, name, SECURE_WRITE_INITIAL, secure_write_steps, predicate), fmt_secure_write, "proved")
            for name, predicate in SECURE_WRITE_SPECS
        )
        checks.extend(
            (_check(RUNTIME_MODEL, name, RUNTIME_INITIAL, runtime_steps, predicate), fmt_runtime, "proved")
            for name, predicate in RUNTIME_SPECS
        )
        return checks

    checks = []
    env_variants = (
        ("accept-unsafe-env", "mutation accepting unsafe env keys or control values corrupts durable configuration", unsafe_env_keys_or_control_values_are_rejected_before_write),
        ("unordered-env", "mutation dropping canonical env ordering makes secret-bearing files unstable", canonical_join_env_keys_precede_unknown_keys_in_stable_order),
        ("keep-stale-group", "mutation keeping a stale group id reattaches the member to the wrong XMTP group", absent_registration_group_removes_stale_xmtp_group_id),
        ("allow-hard-forbidden", "mutation admitting hard-forbidden scopes turns suggestions into unsafe policy", hard_forbidden_scopes_never_enter_join_policy_suggestions),
        ("overwrite-local-decision", "mutation overwriting local decisions defeats user-owned policy priority", existing_local_policy_decisions_are_never_overwritten_and_missing_scopes_default_to_ask),
    )
    checks.extend(
        (_check(ENV_POLICY_MODEL, invariant, ENV_POLICY_INITIAL, env_policy_steps, predicate, mutation), fmt_env_policy, "counterexample")
        for mutation, invariant, predicate in env_variants
    )
    write_variants = (
        ("overlap-write", "mutation overlapping same-path writes breaks the serialized write chain", same_path_secure_write_critical_sections_never_overlap),
        ("rename-before-fsync", "mutation publishing before fsync can expose unwritten file contents", secure_publication_preserves_temp_write_file_fsync_publish_dir_fsync_order),
        ("exclusive-overwrite", "mutation overwriting an exclusive destination destroys existing credentials", exclusive_secure_write_never_replaces_an_existing_destination),
    )
    checks.extend(
        (_check(SECURE_WRITE_MODEL, invariant, SECURE_WRITE_INITIAL, secure_write_steps, predicate, mutation), fmt_secure_write, "counterexample")
        for mutation, invariant, predicate in write_variants
    )
    runtime_variants = (
        ("accept-invalid-seat", "mutation accepting malformed seat records admits keys paths or control text outside the runtime boundary", malformed_persisted_seat_records_fail_closed_before_use_or_save),
        ("wrap-console-port", "mutation wrapping console port allocation can hijack a privileged or foreign port", console_ports_start_at_base_skip_used_and_fail_closed_at_exhaustion),
        ("lenient-loop-guard", "mutation accepting lenient loop guards bypasses the runtime loop bound", loop_guard_override_is_only_decimal_safe_integer_zero_through_one_thousand),
    )
    checks.extend(
        (_check(RUNTIME_MODEL, invariant, RUNTIME_INITIAL, runtime_steps, predicate, mutation), fmt_runtime, "counterexample")
        for mutation, invariant, predicate in runtime_variants
    )
    return checks
