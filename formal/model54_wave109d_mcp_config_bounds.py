"""Model 54 — Wave 109D MCP approval and runtime configuration boundaries.

Grounding in Wave 109D (PR #337) on origin/main:

- ``workers/xmtp-member/src/mcp.ts`` constrains room IDs to 1–128 characters with
  no control characters, requires approval expiry times to be positive safe
  integers in the near future, prunes malformed/expired/far-future approval files,
  and consumes approvals through a hardlink claim, ``lstat`` mode checks, exact
  room/text matching, and single-use unlinking.
- ``workers/xmtp-member/src/runtime/config.ts`` validates ``OWNER_NOTES_PORT`` as
  strict decimal digits in the TCP port range, validates Hub room IDs before use,
  and places ``encodeURIComponent(hubRoomId)`` in the URL path.
- ``workers/xmtp-member/src/runtime/startMember.ts`` reuses the strict port
  normalizer instead of prefix-tolerant integer parsing.

Finite scope: approval files are immutable tuples and directory iteration order is
fixed by the fixture.  The hardlink claim is modeled as an atomic successful or
failed claim boundary, not as a filesystem race in arbitrary OS scheduling.  Time
is fixed inside each fixture so expiry ordering is exact.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal
from urllib.parse import quote

from modelcheck import bfs_check

MCP_MODEL = "wave109d-mcp-roomid-approval-expiry-prune-consume-boundary"
CONFIG_MODEL = "wave109d-runtime-roomid-url-encoding-strict-port-boundary"

McpMutation = Literal[
    "none",
    "roomid-bounds-removed",
    "far-future-accepted",
    "prune-keeps-invalid",
    "claim-without-hardlink",
    "mode-check-skipped",
    "mismatch-consumes",
    "successful-approval-reusable",
]
ConfigMutation = Literal[
    "none",
    "parseint-prefix-accepted",
    "port-range-unchecked",
    "room-validation-removed",
    "unencoded-room-path",
]

NOW = 1_800_000_000_000
MCP_APPROVAL_TTL_MS = 5 * 60_000
MCP_EXPIRY_SLACK_MS = 1_000
MCP_ROOM_ID_MAX_CHARS = 128
PRUNE_LIMIT = 2


# ── MCP approvals ─────────────────────────────────────────────────────

# approval file: (name, room_id, text, expires_at, shape_valid, mode_private, regular_file)
ApprovalFile = tuple[str, str, str, int, bool, bool, bool]

MCP_CASES = (
    "authorize-valid",
    "authorize-long-room",
    "authorize-control-room",
    "consume-valid",
    "consume-expired",
    "consume-far-future",
    "consume-wrong-room",
    "consume-world-readable",
    "consume-corrupt",
    "prune-mixed",
    "prune-over-limit",
)

ROOM = "room-1"
TEXT = "hello owner-approved room"


def _approval(name: str, expires_at: int, *, room: str = ROOM, text: str = TEXT, valid: bool = True, private: bool = True, regular: bool = True) -> ApprovalFile:
    return (name, room, text, expires_at, valid, private, regular)


@dataclass(frozen=True)
class McpState:
    case: str
    step: int = 0
    terminal: bool = False
    files: tuple[ApprovalFile, ...] = ()
    approval_written: bool = False
    write_attempts: int = 0
    consumed: bool = False
    file_removed: bool = False
    claim_hardlink_used: bool = False
    mode_checked_before_read: bool = False
    exact_room_text_compared: bool = False
    error: str = ""
    events: tuple[str, ...] = ()


def _mcp_initial(case: str) -> McpState:
    if case.startswith("consume-"):
        if case == "consume-valid":
            file = _approval("a.json", NOW + 60_000)
        elif case == "consume-expired":
            file = _approval("a.json", NOW - 1)
        elif case == "consume-far-future":
            file = _approval("a.json", NOW + MCP_APPROVAL_TTL_MS + MCP_EXPIRY_SLACK_MS + 1)
        elif case == "consume-wrong-room":
            file = _approval("a.json", NOW + 60_000)
        elif case == "consume-world-readable":
            file = _approval("a.json", NOW + 60_000, private=False)
        else:
            file = _approval("a.json", NOW + 60_000, valid=False)
        return McpState(case, files=(file,))
    if case == "prune-mixed":
        return McpState(case, files=(
            _approval("malformed.json", NOW + 60_000, valid=False),
            _approval("expired.json", NOW - 1),
            _approval("far.json", NOW + MCP_APPROVAL_TTL_MS + MCP_EXPIRY_SLACK_MS + 1),
            _approval("good-soon.json", NOW + 60_000),
            _approval("good-later.json", NOW + 120_000),
        ))
    if case == "prune-over-limit":
        return McpState(case, files=(
            _approval("e10.json", NOW + 10_000),
            _approval("e20.json", NOW + 20_000),
            _approval("e30.json", NOW + 30_000),
            _approval("e05.json", NOW + 5_000),
        ))
    return McpState(case)


MCP_INITIAL = tuple(_mcp_initial(case) for case in MCP_CASES)


def _finish_mcp(state: McpState, **updates) -> McpState:
    return replace(state, terminal=True, **updates)


def _valid_mcp_room(room: str) -> bool:
    return 1 <= len(room) <= MCP_ROOM_ID_MAX_CHARS and not any(ord(ch) < 32 or ord(ch) == 127 for ch in room)


def _plausible_expiry(expires_at: int) -> bool:
    return expires_at > NOW and expires_at <= NOW + MCP_APPROVAL_TTL_MS + MCP_EXPIRY_SLACK_MS


def _case_room(case: str) -> str:
    if case == "authorize-long-room":
        return "r" * (MCP_ROOM_ID_MAX_CHARS + 1)
    if case == "authorize-control-room":
        return "room\rbad"
    return ROOM


def mcp_steps(state: McpState, mutation: McpMutation) -> Iterable[tuple[str, McpState]]:
    if state.terminal:
        return

    if state.case.startswith("authorize-"):
        room = _case_room(state.case)
        valid = _valid_mcp_room(room) or mutation == "roomid-bounds-removed"
        if not valid:
            yield "reject the out-of-bound MCP room identifier before pruning or creating an approval file", _finish_mcp(
                state,
                error="invalid-room-id",
                events=state.events + ("roomid-rejected-before-write",),
            )
            return
        approval = _approval("new.json", NOW + MCP_APPROVAL_TTL_MS, room=room)
        yield "validate the send shape, prune first, then write a five-minute approval file", _finish_mcp(
            state,
            files=state.files + (approval,),
            approval_written=True,
            write_attempts=1,
            events=state.events + ("roomid-validated", "prune-before-write", "write-approval"),
        )
        return

    if state.case.startswith("prune-"):
        prune_invalid = mutation != "prune-keeps-invalid"
        plausible = tuple(
            file for file in state.files
            if file[4] and (not prune_invalid or _plausible_expiry(file[3]))
        )
        if mutation == "far-future-accepted":
            plausible = tuple(file for file in state.files if file[4] and file[3] > NOW)
        if not prune_invalid:
            plausible = state.files
        sorted_plausible = tuple(sorted(plausible, key=lambda file: (file[3], file[0])))
        kept = sorted_plausible[-PRUNE_LIMIT:] if state.case == "prune-over-limit" else sorted_plausible
        removed = tuple(file[0] for file in state.files if file not in kept)
        yield "prune malformed, expired, and far-future approvals before retaining the bounded freshest window", _finish_mcp(
            state,
            files=kept,
            events=state.events + tuple(f"unlink:{name}" for name in removed) + ("retained-bounded-window",),
        )
        return

    file = state.files[0]
    requested_room = "other-room" if state.case == "consume-wrong-room" else ROOM
    hardlink = mutation != "claim-without-hardlink"
    mode_checked = mutation != "mode-check-skipped"
    expiry_ok = _plausible_expiry(file[3]) or (mutation == "far-future-accepted" and file[3] > NOW)
    shape_ok = file[4]
    mode_ok = file[5] and file[6]
    exact = file[1] == requested_room and file[2] == TEXT
    if mutation == "mismatch-consumes":
        exact = True
    success = shape_ok and expiry_ok and exact and (mode_ok or not mode_checked)
    remove_on_success = mutation != "successful-approval-reusable"
    remove_for_bad_expiry = shape_ok and not expiry_ok and mutation != "far-future-accepted"
    removed = (success and remove_on_success) or remove_for_bad_expiry
    events = ["lstat-approval"]
    if hardlink:
        events.append("hardlink-claim")
    else:
        events.append("mutation-direct-read-without-claim")
    if mode_checked:
        events.append("check-regular-file-and-0600-before-read")
    if not shape_ok:
        events.append("reject-malformed-approval")
    elif not expiry_ok:
        events.append("reject-implausible-expiry")
        if remove_for_bad_expiry:
            events.append("unlink-implausible-approval")
    elif not exact:
        events.append("room-or-text-mismatch")
    elif not mode_ok and mode_checked:
        events.append("reject-insecure-file-mode")
    else:
        events.extend(("compare-exact-room-text", "consume-approval"))
        if remove_on_success:
            events.append("unlink-approval-single-use")
    events.append("cleanup-claim")
    yield "consume the approval through one atomic claim, strict file validation, exact matching, and single-use cleanup", _finish_mcp(
        state,
        files=() if removed else state.files,
        consumed=success,
        file_removed=removed,
        claim_hardlink_used=hardlink,
        mode_checked_before_read=mode_checked,
        exact_room_text_compared="compare-exact-room-text" in events,
        events=state.events + tuple(events),
    )


def mcp_room_ids_are_bounded_before_any_approval_file_is_created(state: McpState) -> bool:
    if not state.terminal:
        return True
    if state.case in {"authorize-long-room", "authorize-control-room"}:
        return state.error == "invalid-room-id" and not state.approval_written and state.write_attempts == 0
    if state.case == "authorize-valid":
        return state.approval_written and state.write_attempts == 1 and state.files[-1][3] == NOW + MCP_APPROVAL_TTL_MS
    return True


def mcp_approval_expiry_is_near_future_in_both_prune_and_consume(state: McpState) -> bool:
    if not state.terminal:
        return True
    if state.case in {"consume-expired", "consume-far-future"}:
        return not state.consumed and state.file_removed and "unlink-implausible-approval" in state.events
    if state.case == "prune-mixed":
        names = tuple(file[0] for file in state.files)
        return "expired.json" not in names and "far.json" not in names
    return True


def mcp_prune_removes_invalid_files_and_bounds_the_fresh_plausible_window(state: McpState) -> bool:
    if not state.terminal:
        return True
    if state.case == "prune-mixed":
        names = tuple(file[0] for file in state.files)
        return names == ("good-soon.json", "good-later.json") and "unlink:malformed.json" in state.events
    if state.case == "prune-over-limit":
        names = tuple(file[0] for file in state.files)
        return names == ("e20.json", "e30.json") and len(names) <= PRUNE_LIMIT and "unlink:e10.json" in state.events and "unlink:e05.json" in state.events
    return True


def mcp_consume_uses_atomic_claim_strict_file_checks_and_single_use_unlink(state: McpState) -> bool:
    if not state.terminal or state.case != "consume-valid":
        return True
    if not state.consumed or not state.claim_hardlink_used or not state.mode_checked_before_read or not state.file_removed or state.files != ():
        return False
    required = ("lstat-approval", "hardlink-claim", "check-regular-file-and-0600-before-read", "compare-exact-room-text", "unlink-approval-single-use", "cleanup-claim")
    positions = []
    for event in required:
        if event not in state.events:
            return False
        positions.append(state.events.index(event))
    return positions == sorted(positions)


def mcp_consume_requires_exact_room_text_and_well_formed_approval_shape(state: McpState) -> bool:
    if not state.terminal:
        return True
    if state.case == "consume-wrong-room":
        return not state.consumed and not state.file_removed and state.files != () and "room-or-text-mismatch" in state.events
    if state.case == "consume-corrupt":
        return not state.consumed and not state.file_removed and "reject-malformed-approval" in state.events
    if state.case == "consume-world-readable":
        return not state.consumed and not state.file_removed and "reject-insecure-file-mode" in state.events
    return True


def fmt_mcp(state: McpState) -> str:
    return f"mcp-approval[{state.case}, files={len(state.files)}, consumed={state.consumed}, removed={state.file_removed}]"


# ── Runtime config and Hub binding ────────────────────────────────────

CONFIG_CASES = (
    "port-default",
    "port-valid",
    "port-leading-zero",
    "port-one",
    "port-max",
    "port-suffix",
    "port-zero",
    "port-high",
    "port-space",
    "port-empty",
    "bind-simple",
    "bind-special",
    "bind-empty",
    "bind-long",
    "bind-control",
    "start-pipeline",
)

# case -> input value; None means OWNER_NOTES_PORT absent
PORT_INPUTS = {
    "port-default": None,
    "port-valid": "8787",
    "port-leading-zero": "08787",
    "port-one": "1",
    "port-max": "65535",
    "port-suffix": "8787x",
    "port-zero": "0",
    "port-high": "65536",
    "port-space": " 8787",
    "port-empty": "",
    "start-pipeline": "08787",
}

ROOM_INPUTS = {
    "bind-simple": "room-1",
    "bind-special": "room/a?x=1&y=2",
    "bind-empty": "",
    "bind-long": "r" * 129,
    "bind-control": "room\x7fbad",
}


@dataclass(frozen=True)
class ConfigState:
    case: str
    terminal: bool = False
    accepted: bool = False
    canonical_port: str = ""
    url: str = ""
    error: str = ""
    fetch_attempted: bool = False
    events: tuple[str, ...] = ()


CONFIG_INITIAL = tuple(ConfigState(case) for case in CONFIG_CASES)


def _strict_port(value: str | None, mutation: ConfigMutation) -> tuple[bool, str]:
    text = "8787" if value is None else value
    if mutation == "parseint-prefix-accepted":
        digits = ""
        for ch in text.lstrip():
            if ch.isdigit():
                digits += ch
            else:
                break
        if digits:
            port = int(digits)
            if mutation == "port-range-unchecked" or 1 <= port <= 65_535:
                return True, str(port)
        return False, ""
    syntax_ok = text.isdigit() and 1 <= len(text) <= 5
    if not syntax_ok:
        return False, ""
    port = int(text)
    if mutation != "port-range-unchecked" and not 1 <= port <= 65_535:
        return False, ""
    return True, str(port)


def _valid_config_room(value: str) -> bool:
    return 1 <= len(value) <= 128 and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def config_steps(state: ConfigState, mutation: ConfigMutation) -> Iterable[tuple[str, ConfigState]]:
    if state.terminal:
        return

    if state.case in PORT_INPUTS:
        accepted, canonical = _strict_port(PORT_INPUTS[state.case], mutation)
        if not accepted:
            yield "reject the non-strict or out-of-range owner console port before startup", replace(
                state,
                terminal=True,
                error="invalid_owner_notes_port",
                events=("port-rejected",),
            )
            return
        events = ["strict-decimal-port-accepted"]
        if state.case == "start-pipeline":
            events.append("startMember-uses-normalizeOwnerNotesPort")
        yield "normalize the strict decimal owner console port without whitespace or prefix parsing", replace(
            state,
            terminal=True,
            accepted=True,
            canonical_port=canonical,
            events=tuple(events),
        )
        return

    room = ROOM_INPUTS[state.case]
    valid = _valid_config_room(room) or mutation == "room-validation-removed"
    if not valid:
        yield "reject the malformed Hub room ID before any binding fetch is attempted", replace(
            state,
            terminal=True,
            error="invalid_hub_room_id",
            events=("hub-roomid-rejected-before-fetch",),
        )
        return
    encoded = quote(room, safe="")
    path_part = room if mutation == "unencoded-room-path" else encoded
    yield "build the Hub binding URL with the room ID encoded as exactly one path segment", replace(
        state,
        terminal=True,
        accepted=True,
        url=f"https://hub.example/api/v1/rooms/{path_part}/xmtp-binding",
        fetch_attempted=True,
        events=("hub-roomid-validated", "encodeURIComponent-path-segment", "fetch-xmtp-binding"),
    )


def owner_notes_ports_are_strict_decimal_values_inside_the_tcp_port_range(state: ConfigState) -> bool:
    if not state.terminal or state.case not in PORT_INPUTS:
        return True
    valid_cases = {"port-default", "port-valid", "port-leading-zero", "port-one", "port-max", "start-pipeline"}
    if state.case in valid_cases:
        expected = "8787" if PORT_INPUTS[state.case] in {None, "8787", "08787"} else str(int(PORT_INPUTS[state.case] or "8787"))
        return state.accepted and state.canonical_port == expected and state.error == ""
    return not state.accepted and state.error == "invalid_owner_notes_port" and not state.fetch_attempted


def hub_room_ids_are_bounded_before_binding_fetch(state: ConfigState) -> bool:
    if not state.terminal or state.case not in ROOM_INPUTS:
        return True
    if state.case in {"bind-empty", "bind-long", "bind-control"}:
        return not state.accepted and state.error == "invalid_hub_room_id" and not state.fetch_attempted
    return state.accepted and state.fetch_attempted


def hub_binding_encodes_room_id_as_one_url_path_segment_and_start_pipeline_reuses_strict_port(state: ConfigState) -> bool:
    if not state.terminal:
        return True
    if state.case == "bind-special":
        return state.url == "https://hub.example/api/v1/rooms/room%2Fa%3Fx%3D1%26y%3D2/xmtp-binding"
    if state.case == "bind-simple":
        return state.url == "https://hub.example/api/v1/rooms/room-1/xmtp-binding"
    if state.case == "start-pipeline":
        return state.accepted and state.canonical_port == "8787" and "startMember-uses-normalizeOwnerNotesPort" in state.events
    return True


def fmt_config(state: ConfigState) -> str:
    return f"runtime-config[{state.case}, accepted={state.accepted}, port={state.canonical_port or '-'}, url={state.url or '-'}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _mcp_check(invariant: str, predicate, mutation: McpMutation = "none"):
    return bfs_check(
        model=MCP_MODEL if mutation == "none" else f"{MCP_MODEL}/{mutation}",
        invariant=invariant,
        initial=MCP_INITIAL,
        successors=lambda state: mcp_steps(state, mutation),
        holds=predicate,
    )


def _config_check(invariant: str, predicate, mutation: ConfigMutation = "none"):
    return bfs_check(
        model=CONFIG_MODEL if mutation == "none" else f"{CONFIG_MODEL}/{mutation}",
        invariant=invariant,
        initial=CONFIG_INITIAL,
        successors=lambda state: config_steps(state, mutation),
        holds=predicate,
    )


MCP_SPECS = (
    ("MCP room ids are bounded before any approval file is created", mcp_room_ids_are_bounded_before_any_approval_file_is_created),
    ("MCP approval expiry is near future in both prune and consume", mcp_approval_expiry_is_near_future_in_both_prune_and_consume),
    ("MCP prune removes invalid files and bounds the fresh plausible window", mcp_prune_removes_invalid_files_and_bounds_the_fresh_plausible_window),
    ("MCP consume uses atomic claim strict file checks and single-use unlink", mcp_consume_uses_atomic_claim_strict_file_checks_and_single_use_unlink),
    ("MCP consume requires exact room text and well-formed approval shape", mcp_consume_requires_exact_room_text_and_well_formed_approval_shape),
)

CONFIG_SPECS = (
    ("owner notes ports are strict decimal values inside the TCP port range", owner_notes_ports_are_strict_decimal_values_inside_the_tcp_port_range),
    ("Hub room ids are bounded before binding fetch", hub_room_ids_are_bounded_before_binding_fetch),
    ("Hub binding encodes room id as one URL path segment and start pipeline reuses strict port", hub_binding_encodes_room_id_as_one_url_path_segment_and_start_pipeline_reuses_strict_port),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_mcp_check(name, predicate), fmt_mcp, "proved") for name, predicate in MCP_SPECS]
        checks.extend((_config_check(name, predicate), fmt_config, "proved") for name, predicate in CONFIG_SPECS)
        return checks

    mcp_variants = (
        ("roomid-bounds-removed", "mutation removing MCP room-id bounds creates approvals for ambiguous room identifiers", mcp_room_ids_are_bounded_before_any_approval_file_is_created),
        ("far-future-accepted", "mutation accepting far-future approvals retains reusable send capability beyond the owner approval window", mcp_approval_expiry_is_near_future_in_both_prune_and_consume),
        ("prune-keeps-invalid", "mutation keeping invalid MCP approvals defeats the bounded prune boundary", mcp_prune_removes_invalid_files_and_bounds_the_fresh_plausible_window),
        ("claim-without-hardlink", "mutation consuming without the hardlink claim reopens approval time-of-check races", mcp_consume_uses_atomic_claim_strict_file_checks_and_single_use_unlink),
        ("mode-check-skipped", "mutation skipping approval file mode checks accepts world-readable or non-regular state", mcp_consume_requires_exact_room_text_and_well_formed_approval_shape),
        ("mismatch-consumes", "mutation consuming mismatched room or text executes a different approved send", mcp_consume_requires_exact_room_text_and_well_formed_approval_shape),
        ("successful-approval-reusable", "mutation leaving a consumed approval on disk makes owner approval reusable", mcp_consume_uses_atomic_claim_strict_file_checks_and_single_use_unlink),
    )
    config_variants = (
        ("parseint-prefix-accepted", "mutation accepting parseInt prefixes weakens strict owner-console port validation", owner_notes_ports_are_strict_decimal_values_inside_the_tcp_port_range),
        ("port-range-unchecked", "mutation removing the TCP port range accepts impossible owner-console listeners", owner_notes_ports_are_strict_decimal_values_inside_the_tcp_port_range),
        ("room-validation-removed", "mutation removing Hub room-id validation reaches binding fetch with malformed identifiers", hub_room_ids_are_bounded_before_binding_fetch),
        ("unencoded-room-path", "mutation interpolating raw room ids breaks the single URL path segment boundary", hub_binding_encodes_room_id_as_one_url_path_segment_and_start_pipeline_reuses_strict_port),
    )

    checks = []
    for mutation, invariant, predicate in mcp_variants:
        checks.append((_mcp_check(invariant, predicate, mutation), fmt_mcp, "counterexample"))
    for mutation, invariant, predicate in config_variants:
        checks.append((_config_check(invariant, predicate, mutation), fmt_config, "counterexample"))
    return checks
