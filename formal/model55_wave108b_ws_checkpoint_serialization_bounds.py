"""Model 55 — Wave 108B WebSocket content and checkpoint serialization boundaries.

Grounding in Wave 108B (PR #339) on origin/main:

- ``backend/app/chat/ws_handler.py`` reads ``raw_content`` before any routing or
  persistence work, rejects non-strings and strings containing NUL with
  ``invalid_content``, only then strips whitespace, and persists valid text once.
- ``backend/app/activity/service.py`` calls ``_lock_checkpoint_rooms`` before
  helper/agent signer verification and checkpoint insertion.  On PostgreSQL the
  helper locks each distinct room once in sorted order with ``FOR UPDATE``,
  serializing first-stream ownership claims for concurrent writers.

Finite scope: WebSocket payloads are represented by type/nullness classes rather
than arbitrary Unicode strings.  The checkpoint race models two competing first
writers for one stream and atomic lock/read/write steps; PostgreSQL row-lock
implementation details, signature cryptography, and broader batch validation are
anchored but outside the finite transition system.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

WS_MODEL = "wave108b-ws-content-type-nul-pre-persistence-boundary"
CHECKPOINT_MODEL = "wave108b-checkpoint-room-lock-first-stream-serialization-boundary"

WsMutation = Literal[
    "none",
    "coerce-content-str",
    "nul-accepted",
    "persist-before-validation",
    "trim-validation-skipped",
]
CheckpointMutation = Literal[
    "none",
    "lock-removed",
    "unsorted-lock",
    "lock-after-verify",
]


# ── WebSocket message content boundary ────────────────────────────────

# case -> (kind of raw content, text value used when it is a string)
WS_CASES = {
    "ws-none": ("none", ""),
    "ws-int": ("int", ""),
    "ws-list": ("list", ""),
    "ws-dict": ("dict", ""),
    "ws-nul": ("str", "before\x00after"),
    "ws-empty": ("str", ""),
    "ws-whitespace": ("str", " \t\n"),
    "ws-valid": ("str", "  hello room  "),
}


@dataclass(frozen=True)
class WsState:
    case: str
    terminal: bool = False
    error_code: str = ""
    persisted_content: str = ""
    persist_attempted: bool = False
    broadcast: bool = False
    routing_reached: bool = False
    validation_order_ok: bool = True
    events: tuple[str, ...] = ()


WS_INITIAL = tuple(WsState(case) for case in WS_CASES)


def _coerced(kind: str) -> str:
    return {
        "none": "None",
        "int": "7",
        "list": "['x']",
        "dict": "{'x': 'y'}",
    }[kind]


def ws_steps(state: WsState, mutation: WsMutation) -> Iterable[tuple[str, WsState]]:
    if state.terminal:
        return
    kind, text = WS_CASES[state.case]
    is_string = kind == "str"
    if mutation == "coerce-content-str" and not is_string:
        text = _coerced(kind)
        is_string = True
    has_nul = is_string and "\x00" in text
    invalid_shape = (not is_string) or (has_nul and mutation != "nul-accepted")

    events = ["read-raw-content"]
    persisted = ""
    persist_attempted = False
    validation_order_ok = True
    if mutation == "persist-before-validation" and state.case in {"ws-none", "ws-int", "ws-nul"}:
        persisted = text or _coerced(kind)
        persist_attempted = True
        validation_order_ok = False
        events.append("mutation-persist-before-validation")

    if invalid_shape:
        yield "reject non-string or NUL-bearing content with invalid_content before routing or persistence", replace(
            state,
            terminal=True,
            error_code="invalid_content",
            persisted_content=persisted,
            persist_attempted=persist_attempted,
            validation_order_ok=validation_order_ok,
            events=tuple(events + ["validate-type-and-nul", "reject-invalid-content"]),
        )
        return

    stripped = text.strip()
    if not stripped and mutation != "trim-validation-skipped":
        yield "reject whitespace-only content as missing without persistence", replace(
            state,
            terminal=True,
            error_code="content_required",
            events=tuple(events + ["validate-type-and-nul", "strip-content", "reject-empty-content"]),
        )
        return

    final_text = stripped if mutation != "trim-validation-skipped" else text
    yield "validate first, then route and persist exactly one stripped text message", replace(
        state,
        terminal=True,
        persisted_content=final_text,
        persist_attempted=True,
        broadcast=True,
        routing_reached=True,
        events=tuple(events + ["validate-type-and-nul", "strip-content", "routing-and-target-checks", "persist-message", "broadcast-message"]),
    )


def non_string_content_is_invalid_before_any_persistence(state: WsState) -> bool:
    if not state.terminal or WS_CASES[state.case][0] == "str":
        return True
    return state.error_code == "invalid_content" and not state.persist_attempted and not state.routing_reached and state.validation_order_ok


def nul_content_is_invalid_before_any_persistence(state: WsState) -> bool:
    if not state.terminal or state.case != "ws-nul":
        return True
    return state.error_code == "invalid_content" and not state.persist_attempted and not state.routing_reached and state.validation_order_ok


def rejected_content_never_persists_broadcasts_or_reaches_routing(state: WsState) -> bool:
    if not state.terminal or not state.error_code:
        return True
    return not state.persist_attempted and not state.broadcast and not state.routing_reached


def valid_content_persists_exactly_once_and_whitespace_is_not_a_message(state: WsState) -> bool:
    if not state.terminal:
        return True
    if state.case == "ws-valid":
        return state.persisted_content == "hello room" and state.persist_attempted and state.broadcast and not state.error_code
    if state.case in {"ws-empty", "ws-whitespace"}:
        return state.error_code == "content_required" and not state.persist_attempted and not state.broadcast
    return True


def fmt_ws(state: WsState) -> str:
    return f"ws[{state.case}, err={state.error_code or '-'}, persisted={state.persisted_content!r}, route={state.routing_reached}]"


# ── Checkpoint room-lock serialization boundary ───────────────────────

CHECKPOINT_CASES = ("race-first-claim", "lock-order-multiroom")
ACTORS = ("A", "B")
SIGNERS = {"A": "0xowner", "B": "0xseat"}


@dataclass(frozen=True)
class CheckpointState:
    case: str
    terminal: bool = False
    step: int = 0
    pc_a: str = "waiting"
    pc_b: str = "waiting"
    in_critical: tuple[str, ...] = ()
    saw_a: str = ""
    saw_b: str = ""
    accepted_signers: tuple[str, ...] = ()
    status_a: str = ""
    status_b: str = ""
    lock_sequence: tuple[str, ...] = ()
    events: tuple[str, ...] = ()


CHECKPOINT_INITIAL = tuple(CheckpointState(case) for case in CHECKPOINT_CASES)


def _pc(state: CheckpointState, actor: str) -> str:
    return state.pc_a if actor == "A" else state.pc_b


def _with_pc(state: CheckpointState, actor: str, pc: str, **updates) -> CheckpointState:
    if actor == "A":
        return replace(state, pc_a=pc, **updates)
    return replace(state, pc_b=pc, **updates)


def _saw(state: CheckpointState, actor: str) -> str:
    return state.saw_a if actor == "A" else state.saw_b


def _status(status_a: str, status_b: str) -> bool:
    return bool(status_a and status_b)


def _checkpoint_actor_steps(state: CheckpointState, actor: str, mutation: CheckpointMutation) -> Iterable[tuple[str, CheckpointState]]:
    pc = _pc(state, actor)
    if pc == "waiting":
        if mutation != "lock-removed" and state.in_critical:
            return
        entered = tuple(sorted(state.in_critical + (actor,)))
        if mutation == "lock-after-verify":
            events = state.events + (f"verify-signature:{actor}", f"lock-room:{actor}", f"enter-critical:{actor}")
        else:
            events = state.events + (f"lock-room:{actor}", f"verify-signature:{actor}", f"enter-critical:{actor}")
        yield f"{actor} enters the per-room checkpoint critical section after locking and verification", _with_pc(
            state,
            actor,
            "critical",
            in_critical=entered,
            events=events,
        )
        return

    if pc == "critical":
        owner = state.accepted_signers[0] if state.accepted_signers else ""
        updates = {"events": state.events + (f"read-stream-owner:{actor}={owner or 'none'}",)}
        if actor == "A":
            updates["saw_a"] = owner
        else:
            updates["saw_b"] = owner
        yield f"{actor} reads the current first-stream owner inside the room-row critical section", _with_pc(
            state,
            actor,
            "read",
            **updates,
        )
        return

    if pc != "read":
        return

    signer = SIGNERS[actor]
    saw = _saw(state, actor)
    accepted = state.accepted_signers
    status = "403"
    events = state.events
    if not saw:
        accepted = accepted + (signer,)
        status = "200"
        events += (f"insert-first-owner:{actor}={signer}",)
    elif saw == signer:
        status = "200-duplicate"
        events += (f"duplicate-first-owner:{actor}",)
    else:
        events += (f"reject-owner-conflict:{actor}",)
    remaining = tuple(item for item in state.in_critical if item != actor)
    status_updates = {"status_a": status, "status_b": state.status_b} if actor == "A" else {"status_a": state.status_a, "status_b": status}
    next_state = _with_pc(
        state,
        actor,
        "done",
        in_critical=remaining,
        accepted_signers=accepted,
        events=events + (f"exit-critical:{actor}",),
        **status_updates,
    )
    yield f"{actor} finishes the serialized first-stream ownership decision and releases the room row", replace(
        next_state,
        terminal=_status(next_state.status_a, next_state.status_b) and not next_state.in_critical,
    )


def checkpoint_steps(state: CheckpointState, mutation: CheckpointMutation) -> Iterable[tuple[str, CheckpointState]]:
    if state.terminal:
        return

    if state.case == "lock-order-multiroom":
        if mutation == "unsorted-lock":
            sequence = ("b", "a", "b")
        else:
            sequence = ("a", "b")
        events = tuple(f"lock-room:{room}" for room in sequence) + ("verify-signatures", "read-stream-ownership")
        if mutation == "lock-after-verify":
            events = ("verify-signatures",) + events
        yield "lock distinct checkpoint rooms in sorted order before signer verification and ownership reads", replace(
            state,
            terminal=True,
            step=1,
            lock_sequence=sequence,
            events=events,
        )
        return

    for actor in ACTORS:
        yield from _checkpoint_actor_steps(state, actor, mutation)


def postgres_checkpoint_lock_precedes_verification_and_ownership_reads(state: CheckpointState) -> bool:
    if not state.terminal:
        return True
    if state.case == "lock-order-multiroom":
        locks = [index for index, event in enumerate(state.events) if event.startswith("lock-room:")]
        verify = state.events.index("verify-signatures")
        read = state.events.index("read-stream-ownership")
        return bool(locks) and max(locks) < verify < read
    for actor in ACTORS:
        lock = f"lock-room:{actor}"
        verify = f"verify-signature:{actor}"
        read = f"read-stream-owner:{actor}="
        if lock not in state.events or verify not in state.events:
            return False
        if state.events.index(lock) >= state.events.index(verify):
            return False
        if not any(event.startswith(read) for event in state.events):
            return False
    return True


def checkpoint_room_locks_are_sorted_unique_and_before_use(state: CheckpointState) -> bool:
    if not state.terminal or state.case != "lock-order-multiroom":
        return True
    return state.lock_sequence == ("a", "b") and len(set(state.lock_sequence)) == len(state.lock_sequence)


def concurrent_first_checkpoint_claims_cannot_split_stream_ownership(state: CheckpointState) -> bool:
    if state.case != "race-first-claim":
        return True
    if len(set(state.accepted_signers)) > 1:
        return False
    if not state.terminal:
        return True
    statuses = sorted((state.status_a, state.status_b))
    return len(set(state.accepted_signers)) == 1 and statuses == ["200", "403"]


def fmt_checkpoint(state: CheckpointState) -> str:
    return (
        f"checkpoint[{state.case}, pc=({state.pc_a},{state.pc_b}), owners={state.accepted_signers}, "
        f"status=({state.status_a or '-'},{state.status_b or '-'})]"
    )


# ── Harness ───────────────────────────────────────────────────────────


def _ws_check(invariant: str, predicate, mutation: WsMutation = "none"):
    return bfs_check(
        model=WS_MODEL if mutation == "none" else f"{WS_MODEL}/{mutation}",
        invariant=invariant,
        initial=WS_INITIAL,
        successors=lambda state: ws_steps(state, mutation),
        holds=predicate,
    )


def _checkpoint_check(invariant: str, predicate, mutation: CheckpointMutation = "none"):
    return bfs_check(
        model=CHECKPOINT_MODEL if mutation == "none" else f"{CHECKPOINT_MODEL}/{mutation}",
        invariant=invariant,
        initial=CHECKPOINT_INITIAL,
        successors=lambda state: checkpoint_steps(state, mutation),
        holds=predicate,
    )


WS_SPECS = (
    ("non-string content is invalid before any persistence", non_string_content_is_invalid_before_any_persistence),
    ("NUL content is invalid before any persistence", nul_content_is_invalid_before_any_persistence),
    ("rejected content never persists broadcasts or reaches routing", rejected_content_never_persists_broadcasts_or_reaches_routing),
    ("valid content persists exactly once and whitespace is not a message", valid_content_persists_exactly_once_and_whitespace_is_not_a_message),
)

CHECKPOINT_SPECS = (
    ("PostgreSQL checkpoint locks precede verification and ownership reads", postgres_checkpoint_lock_precedes_verification_and_ownership_reads),
    ("checkpoint room locks are sorted unique and before use", checkpoint_room_locks_are_sorted_unique_and_before_use),
    ("concurrent first checkpoint claims cannot split stream ownership", concurrent_first_checkpoint_claims_cannot_split_stream_ownership),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_ws_check(name, predicate), fmt_ws, "proved") for name, predicate in WS_SPECS]
        checks.extend((_checkpoint_check(name, predicate), fmt_checkpoint, "proved") for name, predicate in CHECKPOINT_SPECS)
        return checks

    ws_variants = (
        ("coerce-content-str", "mutation coercing non-string websocket content persists attacker-controlled string representations", non_string_content_is_invalid_before_any_persistence),
        ("nul-accepted", "mutation accepting NUL-bearing websocket content reaches the PostgreSQL persistence boundary", nul_content_is_invalid_before_any_persistence),
        ("persist-before-validation", "mutation persisting before content validation violates the zero-write rejection boundary", rejected_content_never_persists_broadcasts_or_reaches_routing),
        ("trim-validation-skipped", "mutation skipping whitespace validation persists empty message bodies", valid_content_persists_exactly_once_and_whitespace_is_not_a_message),
    )
    checkpoint_variants = (
        ("lock-removed", "mutation removing the room row lock lets concurrent first writers split stream ownership", concurrent_first_checkpoint_claims_cannot_split_stream_ownership),
        ("unsorted-lock", "mutation using unsorted duplicate room locks breaks the deadlock-free lock order boundary", checkpoint_room_locks_are_sorted_unique_and_before_use),
        ("lock-after-verify", "mutation verifying before the room lock reopens unchecked ownership-read ordering", postgres_checkpoint_lock_precedes_verification_and_ownership_reads),
    )

    checks = [(_ws_check(invariant, predicate, mutation), fmt_ws, "counterexample") for mutation, invariant, predicate in ws_variants]
    checks.extend((_checkpoint_check(invariant, predicate, mutation), fmt_checkpoint, "counterexample") for mutation, invariant, predicate in checkpoint_variants)
    return checks
