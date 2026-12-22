"""Model 55 — Wave 110D MCP approval issuance serialization boundaries.

Grounding in Wave 110D (PR #341) on origin/main:

- ``workers/xmtp-member/src/mcp.ts`` serializes ``authorizeMcpSend`` calls in
  ``approvalIssueChains`` by resolved state directory.  Each queued operation
  validates the approval shape, prunes to ``MAX_MCP_APPROVAL_FILES - 1`` and only
  then writes its unique approval file.
- The chain tail is stored through ``run.catch(() => {})`` so a failed write
  propagates to that caller without poisoning later issuers.  Tail cleanup
  removes the map entry only when it is still the same tail promise.
- ``MAX_MCP_APPROVAL_FILES`` remains the hard ceiling; successful issuance means
  the approval is durably written before the id is returned.

Finite scope: the model uses a scaled file ceiling of four to make the exact
interleaving small enough for exhaustive BFS; the ordering and arithmetic are
unchanged.  Approval names are unique writer ids, directory entries are immutable
tuples, and write failures are atomic success/failure boundaries rather than
partial filesystem bytes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MODEL = "wave110d-mcp-approval-issue-chain-prune-write-ceiling-boundary"

Mutation = Literal[
    "none",
    "queue-removed",
    "write-without-prune",
    "invalid-input-written",
    "failure-poisons-chain",
    "return-before-write",
]

CAP = 4
RACE_INITIAL_FILES = ("f0", "f1", "f2", "f3")
CASES = (
    "race-two-writers",
    "write-failure-then-success",
    "invalid-room-control",
    "invalid-text-empty",
    "success-durable",
)
WRITERS = ("w1", "w2")


@dataclass(frozen=True)
class McpIssueState:
    case: str
    terminal: bool = False
    step: int = 0
    files: tuple[str, ...] = ()
    pc_w1: str = "waiting"
    pc_w2: str = "waiting"
    active: tuple[str, ...] = ()
    victim_w1: str = ""
    victim_w2: str = ""
    result_w1: str = ""
    result_w2: str = ""
    events: tuple[str, ...] = ()


def _initial(case: str) -> McpIssueState:
    if case == "race-two-writers":
        return McpIssueState(case, files=RACE_INITIAL_FILES)
    if case == "write-failure-then-success":
        return McpIssueState(case, files=("seed",))
    return McpIssueState(case)


INITIAL = tuple(_initial(case) for case in CASES)


def _pc(state: McpIssueState, writer: str) -> str:
    return state.pc_w1 if writer == "w1" else state.pc_w2


def _with_pc(state: McpIssueState, writer: str, pc: str, **updates) -> McpIssueState:
    if writer == "w1":
        return replace(state, pc_w1=pc, **updates)
    return replace(state, pc_w2=pc, **updates)


def _victim(state: McpIssueState, writer: str) -> str:
    return state.victim_w1 if writer == "w1" else state.victim_w2


def _result_key(writer: str) -> str:
    return "result_w1" if writer == "w1" else "result_w2"


def _writer_file(writer: str) -> str:
    return f"approval-{writer}.json"


def _writers_for_case(state: McpIssueState) -> tuple[str, ...]:
    if state.case in {"race-two-writers", "write-failure-then-success"}:
        return WRITERS
    return ("w1",)


def _all_done(state: McpIssueState) -> bool:
    return all(_pc(state, writer) == "done" for writer in _writers_for_case(state))


def _writer_steps(state: McpIssueState, writer: str, mutation: Mutation) -> Iterable[tuple[str, McpIssueState]]:
    pc = _pc(state, writer)
    if pc == "waiting":
        if mutation == "failure-poisons-chain" and state.result_w1 == "error":
            return
        if mutation != "queue-removed" and state.active:
            return
        active = tuple(sorted(state.active + (writer,)))
        yield f"{writer} enters the same-directory approval issuance chain", _with_pc(
            state,
            writer,
            "entered",
            active=active,
            events=state.events + (f"enter:{writer}",),
        )
        return

    if pc == "entered":
        if mutation == "write-without-prune":
            files = tuple(sorted(state.files + (_writer_file(writer),)))
            updates = {
                "files": files,
                "active": tuple(item for item in state.active if item != writer),
                "events": state.events + (f"mutation-write-without-prune:{writer}", f"durable-write:{writer}", f"exit:{writer}"),
                _result_key(writer): "success",
            }
            next_state = _with_pc(state, writer, "done", **updates)
            yield f"mutation: {writer} writes an approval before pruning", replace(next_state, terminal=_all_done(next_state))
            return
        victim = state.files[0] if len(state.files) >= CAP else ""
        updates = {"events": state.events + (f"prune-scan:{writer}:{victim or 'none'}",)}
        key = "victim_w1" if writer == "w1" else "victim_w2"
        updates[key] = victim
        yield f"{writer} validates input and scans the bounded prune window before writing", _with_pc(
            state,
            writer,
            "scanned",
            **updates,
        )
        return

    if pc == "scanned":
        victim = _victim(state, writer)
        files = tuple(item for item in state.files if item != victim) if victim else state.files
        yield f"{writer} unlinks the oldest overflow approval inside its serialized prune critical section", _with_pc(
            state,
            writer,
            "unlinked",
            files=files,
            events=state.events + (f"prune-unlink:{writer}:{victim or 'none'}",),
        )
        return

    if pc != "unlinked":
        return

    fails = state.case == "write-failure-then-success" and writer == "w1"
    if fails:
        result = "error"
        files = state.files
        write_event = f"write-error:{writer}"
    else:
        result = "success"
        files = tuple(sorted(state.files + (_writer_file(writer),)))
        write_event = f"durable-write:{writer}"
    updates = {
        "files": files,
        "active": tuple(item for item in state.active if item != writer),
        "events": state.events + (write_event, f"return-{result}:{writer}", f"exit:{writer}"),
        _result_key(writer): result,
    }
    next_state = _with_pc(state, writer, "done", **updates)
    terminal = _all_done(next_state)
    if mutation == "failure-poisons-chain" and state.case == "write-failure-then-success" and writer == "w1":
        terminal = True
    yield f"{writer} finishes after the durable write boundary and releases the issuance chain", replace(
        next_state,
        terminal=terminal,
    )


def mcp_steps(state: McpIssueState, mutation: Mutation) -> Iterable[tuple[str, McpIssueState]]:
    if state.terminal:
        return

    if state.case in {"invalid-room-control", "invalid-text-empty"}:
        if mutation == "invalid-input-written":
            yield "mutation: write a syntactically invalid approval without schema rejection", replace(
                state,
                terminal=True,
                files=(_writer_file("w1"),),
                result_w1="success",
                events=("mutation-invalid-input-written",),
            )
            return
        yield "reject invalid room or text shape before pruning or creating an approval file", replace(
            state,
            terminal=True,
            result_w1="error",
            events=("schema-validation", "reject-before-prune-write"),
        )
        return

    if state.case == "success-durable":
        if mutation == "return-before-write":
            yield "mutation: return the approval id before the durable write completes", replace(
                state,
                terminal=True,
                result_w1="success",
                events=("mutation-return-id", "durable-write-missing"),
            )
            return
        yield "validate prune write and only then return the approval id", replace(
            state,
            terminal=True,
            files=(_writer_file("w1"),),
            result_w1="success",
            events=("schema-validation", "prune-before-write", "durable-write:w1", "return-success:w1"),
        )
        return

    for writer in _writers_for_case(state):
        yield from _writer_steps(state, writer, mutation)


def same_directory_issuance_critical_sections_never_overlap(state: McpIssueState) -> bool:
    if state.case not in {"race-two-writers", "write-failure-then-success"}:
        return True
    return len(state.active) <= 1


def concurrent_issuance_never_exceeds_the_approval_file_ceiling(state: McpIssueState) -> bool:
    if state.case not in {"race-two-writers", "write-failure-then-success"}:
        return True
    return len(state.files) <= CAP


def every_approval_write_is_preceded_by_that_issuers_prune(state: McpIssueState) -> bool:
    if state.case not in {"race-two-writers", "write-failure-then-success"}:
        return True
    for writer in _writers_for_case(state):
        write = f"durable-write:{writer}"
        scan = f"prune-scan:{writer}:"
        unlink = f"prune-unlink:{writer}:"
        if write not in state.events:
            continue
        scan_positions = [index for index, event in enumerate(state.events) if event.startswith(scan)]
        unlink_positions = [index for index, event in enumerate(state.events) if event.startswith(unlink)]
        if not scan_positions or not unlink_positions:
            return False
        if not scan_positions[0] < unlink_positions[0] < state.events.index(write):
            return False
    return True


def invalid_approval_input_is_rejected_before_prune_or_write(state: McpIssueState) -> bool:
    if not state.terminal or state.case not in {"invalid-room-control", "invalid-text-empty"}:
        return True
    return state.result_w1 == "error" and state.files == () and state.events == ("schema-validation", "reject-before-prune-write")


def failed_writes_propagate_without_poisoning_later_same_directory_issuers(state: McpIssueState) -> bool:
    if not state.terminal or state.case != "write-failure-then-success":
        return True
    return (
        state.result_w1 == "error"
        and "approval-w1.json" not in state.files
        and state.result_w2 == "success"
        and "approval-w2.json" in state.files
    )


def successful_authorization_returns_only_after_exactly_one_durable_file_write(state: McpIssueState) -> bool:
    if not state.terminal or state.case != "success-durable":
        return True
    write_index = state.events.index("durable-write:w1") if "durable-write:w1" in state.events else -1
    return_index = state.events.index("return-success:w1") if "return-success:w1" in state.events else -1
    return (
        state.result_w1 == "success"
        and state.files == ("approval-w1.json",)
        and write_index >= 0
        and write_index < return_index
    )


def fmt_mcp_issue(state: McpIssueState) -> str:
    return f"mcp-issue[{state.case}, files={len(state.files)}, active={state.active}, results=({state.result_w1 or '-'},{state.result_w2 or '-'})]"


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=invariant,
        initial=INITIAL,
        successors=lambda state: mcp_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("same directory issuance critical sections never overlap", same_directory_issuance_critical_sections_never_overlap),
    ("concurrent issuance never exceeds the approval file ceiling", concurrent_issuance_never_exceeds_the_approval_file_ceiling),
    ("every approval write is preceded by that issuers prune", every_approval_write_is_preceded_by_that_issuers_prune),
    ("invalid approval input is rejected before prune or write", invalid_approval_input_is_rejected_before_prune_or_write),
    ("failed writes propagate without poisoning later same directory issuers", failed_writes_propagate_without_poisoning_later_same_directory_issuers),
    ("successful authorization returns only after exactly one durable file write", successful_authorization_returns_only_after_exactly_one_durable_file_write),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_mcp_issue, "proved") for name, predicate in SPECS]

    variants = (
        ("queue-removed", "mutation removing the per-directory issue chain overlaps prune/write critical sections", same_directory_issuance_critical_sections_never_overlap),
        ("queue-removed", "mutation removing the per-directory issue chain exceeds the approval file ceiling", concurrent_issuance_never_exceeds_the_approval_file_ceiling),
        ("write-without-prune", "mutation writing before prune breaks the bounded approval retention boundary", every_approval_write_is_preceded_by_that_issuers_prune),
        ("invalid-input-written", "mutation writing invalid approval input bypasses schema validation", invalid_approval_input_is_rejected_before_prune_or_write),
        ("failure-poisons-chain", "mutation poisoning the promise chain blocks later same-directory issuers after one write failure", failed_writes_propagate_without_poisoning_later_same_directory_issuers),
        ("return-before-write", "mutation returning before the durable write turns approval ids into undurable capabilities", successful_authorization_returns_only_after_exactly_one_durable_file_write),
    )
    return [(_check(invariant, predicate, mutation), fmt_mcp_issue, "counterexample") for mutation, invariant, predicate in variants]
