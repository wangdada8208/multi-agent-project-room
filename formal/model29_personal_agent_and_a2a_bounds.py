"""Model 29 — bounded A2A egress and dialogue capacity, atomic personal-agent config writes, and once-only remote MCP secrets.

Grounding (real code, origin/main 075e786):

- ``_bounded_materialized_request`` streams only inside the HTTP context,
  rejects every 3xx response, raises ``SSRFValidationError`` when the body
  crosses ``MAX_AGENT_RESPONSE_BYTES`` (1 MiB), and converts the overall
  ``asyncio.timeout`` into the same fail-closed error.  Callers receive an
  already-materialized response rather than a live stream:
  ``backend/app/a2a/url_policy.py``.
- ``rpc_dialogues_run`` checks room permission before capacity, stores the
  dialogue and reserves its ``RUNNING_LOOPS`` slot before ``create_task``, and
  removes both pieces of state when task creation raises.  The shared bounds
  are ``MAX_RUNNING_LOOPS = 5`` and ``MAX_DIALOGUES = 128``:
  ``backend/app/a2a/dialogue_loop.py`` and ``backend/app/a2a/dialogue_common.py``.
  ``A2AClientPool`` evicts least-recently-used entries whenever insertion
  exceeds ``_max_entries``: ``backend/app/a2a/client.py``.
- The helper classifies install/remove/probe as ``owner-write``, requires a
  loopback-or-CLI owner boundary plus a local session before dispatch, validates
  ``seatId``, and currently requires ``confirm === true`` for ``install-mcp``
  only.  In 075e786 ``remove-mcp`` does not yet require confirmation; Wave 84B
  PR #266 is separately adding that line.  This model deliberately describes
  075e786, not the pending fix: ``workers/xmtp-member/src/helper/server.ts``
  and ``workers/xmtp-member/src/helper/agentIntegrations.ts``.
- ``atomicEditTextFile`` validates the target before editing, rejects symlink
  or invalid parents, symlink/hardlinked/non-regular/oversized/invalid-UTF-8
  files, serializes same-path edits, writes a 0600 temporary file, fsyncs it,
  and atomically renames it with backup restoration on failure:
  ``workers/xmtp-member/src/configWrite/atomic.ts`` and ``install.ts``.
- ``useRemoteMcpTokens`` writes only ``remoteMcpTokenMetadata(created)`` into
  TanStack Query cache.  The full secret remains component-local state tagged
  with its issuing ``roomId``; room changes, explicit hiding, and unmount make
  it unreadable.  Encrypted rooms render the fail-closed E2EE warning:
  ``frontend/src/hooks/agents/useRemoteMcpTokens.ts``,
  ``frontend/src/components/agents/remote/RemoteMcpSection.tsx``, and
  ``frontend/src/components/agents/remote/InstinctConnectCard.tsx``.

Finite scope: three orthogonal machines avoid a product of unrelated state.
The A2A machine is a disjoint union of one symbolic outbound response, two
concurrent dialogue-start attempts beginning near the capacity frontier, and a
three-name/two-slot LRU pool.  The personal-agent machine separates boundary
requests, one atomic file edit, and one MCP connection-file read.  The frontend
machine uses rooms A/B, one issued secret, at most two room switches, and an
explicit render step.  Time and bytes are normalized to just enough values to
cross the real 65 second and 1 MiB boundaries.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

A2AMutation = Literal[
    "none",
    "redirect-passed-through",
    "oversize-delivered",
    "timeout-partial-success",
    "create-task-leaks-reservation",
    "pool-eviction-disabled",
]
PersonalMutation = Literal[
    "none",
    "cross-origin-write-allowed",
    "missing-session-write-allowed",
    "install-confirmation-skipped",
    "rejected-write-reaches-editor",
    "unsafe-target-accepted",
    "atomic-write-exposes-partial",
    "unsafe-mcp-connection-accepted",
    "mcp-token-returned",
]
SecretMutation = Literal[
    "none",
    "cache-stores-created-token",
    "secret-not-room-scoped",
    "clear-keeps-secret",
    "encrypted-warning-missing",
    "secret-persisted",
]

A2A_MODEL = "a2a-outbound-and-dialogue-bounds"
PERSONAL_MODEL = "personal-agent-config-atomic-safety"
SECRET_MODEL = "frontend-remote-mcp-once-secret"


# ── A2A bounded outbound responses, dialogue slots, and client pool ───────


MAX_AGENT_RESPONSE_BYTES = 1024 * 1024
OUTBOUND_TOTAL_TIMEOUT_SECONDS = 65
OUTBOUND_FAST_CHUNK_BYTES = 600_000
OUTBOUND_FAST_CHUNK_SECONDS = 10
OUTBOUND_SLOW_CHUNK_BYTES = 300_000
OUTBOUND_SLOW_CHUNK_SECONDS = 40
MAX_RUNNING_LOOPS = 5
MAX_DIALOGUES = 128
INITIAL_RUNNING_LOOPS = 4
INITIAL_DIALOGUES = 127
POOL_MAX_ENTRIES = 2
POOL_NAMES = ("agent-a", "agent-b", "agent-c")


@dataclass(frozen=True)
class A2AState:
    mode: str  # start / outbound / dialogue / pool

    out_kind: str  # none / small / large / redirect / slow
    out_phase: str  # idle / open / done / error
    out_status: str  # none / ok / redirect
    out_stream_open: bool
    out_bytes_seen: int
    out_body_complete: bool
    out_elapsed: int
    out_error: str  # none / ssrf
    out_caller_bytes: int
    out_caller_materialized: bool
    out_caller_live_stream: bool

    dlg_running: int
    dlg_dialogues: int
    dlg_phases: tuple[str, str]
    dlg_slots: int  # bitmask: which modeled attempt currently owns a running slot
    dlg_entries: int  # bitmask: which modeled attempt owns a retained dialogue entry

    pool_entries: tuple[str, ...]


A2A_INITIAL = A2AState(
    mode="start",
    out_kind="none",
    out_phase="idle",
    out_status="none",
    out_stream_open=False,
    out_bytes_seen=0,
    out_body_complete=False,
    out_elapsed=0,
    out_error="none",
    out_caller_bytes=0,
    out_caller_materialized=False,
    out_caller_live_stream=False,
    dlg_running=0,
    dlg_dialogues=0,
    dlg_phases=("idle", "idle"),
    dlg_slots=0,
    dlg_entries=0,
    pool_entries=(),
)


def outbound_body_size(kind: str) -> int:
    if kind in ("small", "redirect"):
        return OUTBOUND_FAST_CHUNK_BYTES
    if kind == "large":
        return OUTBOUND_FAST_CHUNK_BYTES * 2
    if kind == "slow":
        return OUTBOUND_SLOW_CHUNK_BYTES * 2
    return 0


def outbound_chunk_size(kind: str) -> int:
    return OUTBOUND_SLOW_CHUNK_BYTES if kind == "slow" else OUTBOUND_FAST_CHUNK_BYTES


def outbound_chunk_seconds(kind: str) -> int:
    return OUTBOUND_SLOW_CHUNK_SECONDS if kind == "slow" else OUTBOUND_FAST_CHUNK_SECONDS


def outbound_error(state: A2AState, reason: str, elapsed: int | None = None) -> A2AState:
    return replace(
        state,
        out_phase="error",
        out_error=reason,
        out_stream_open=False,
        out_elapsed=state.out_elapsed if elapsed is None else elapsed,
        out_caller_bytes=0,
        out_caller_materialized=False,
        out_caller_live_stream=False,
    )


def outbound_deliver(
    state: A2AState,
    *,
    bytes_seen: int,
    complete: bool,
    materialized: bool,
    live_stream: bool = False,
) -> A2AState:
    return replace(
        state,
        out_phase="done",
        out_stream_open=live_stream,
        out_bytes_seen=bytes_seen,
        out_body_complete=complete,
        out_caller_bytes=bytes_seen,
        out_caller_materialized=materialized,
        out_caller_live_stream=live_stream,
    )


def outbound_steps(state: A2AState, mutation: A2AMutation) -> Iterable[tuple[str, A2AState]]:
    if state.out_phase != "open":
        return

    if state.out_status == "redirect" and mutation != "redirect-passed-through":
        yield "3xx response is rejected inside the stream context and the underlying stream closes", outbound_error(
            state,
            "ssrf",
        )
        return

    body_size = outbound_body_size(state.out_kind)
    if state.out_bytes_seen >= body_size:
        yield "the complete bounded body is materialized, the stream context closes, and only then control returns", outbound_deliver(
            state,
            bytes_seen=state.out_bytes_seen,
            complete=True,
            materialized=True,
        )
        return

    chunk = min(outbound_chunk_size(state.out_kind), body_size - state.out_bytes_seen)
    elapsed_after_chunk = state.out_elapsed + outbound_chunk_seconds(state.out_kind)
    if elapsed_after_chunk > OUTBOUND_TOTAL_TIMEOUT_SECONDS:
        if mutation == "timeout-partial-success":
            yield "mutation: the total timeout returns a partial successful response instead of failing closed", outbound_deliver(
                replace(state, out_elapsed=OUTBOUND_TOTAL_TIMEOUT_SECONDS),
                bytes_seen=state.out_bytes_seen,
                complete=False,
                materialized=False,
            )
        else:
            yield "the 65 second total timeout fires before the next chunk and is converted to SSRFValidationError", outbound_error(
                state,
                "ssrf",
                elapsed=OUTBOUND_TOTAL_TIMEOUT_SECONDS,
            )
        return

    bytes_after_chunk = state.out_bytes_seen + chunk
    next_open = replace(
        state,
        out_bytes_seen=bytes_after_chunk,
        out_elapsed=elapsed_after_chunk,
    )
    if bytes_after_chunk > MAX_AGENT_RESPONSE_BYTES:
        if mutation == "oversize-delivered":
            yield "mutation: a body over 1 MiB is materialized and returned to the caller", outbound_deliver(
                next_open,
                bytes_seen=bytes_after_chunk,
                complete=True,
                materialized=True,
            )
        else:
            yield "crossing the 1 MiB response ceiling raises SSRFValidationError before the chunk is exposed", outbound_error(
                next_open,
                "ssrf",
            )
        return

    if bytes_after_chunk == body_size:
        yield "the final bounded chunk is materialized and the response stream closes before return", outbound_deliver(
            next_open,
            bytes_seen=bytes_after_chunk,
            complete=True,
            materialized=True,
        )
    else:
        yield f"read a bounded {chunk}-byte chunk while the stream remains internally owned", next_open


def dialogue_capacity_reserve(state: A2AState, index: int) -> tuple[str, A2AState]:
    phases = list(state.dlg_phases)
    if state.dlg_running >= MAX_RUNNING_LOOPS or state.dlg_dialogues >= MAX_DIALOGUES:
        phases[index] = "rejected-capacity"
        return (
            f"dialogue attempt {index + 1} is rejected at capacity without reserving a slot",
            replace(state, dlg_phases=tuple(phases)),
        )
    phases[index] = "reserved"
    return (
        f"dialogue attempt {index + 1} atomically stores the dialogue and pre-reserves its running slot",
        replace(
            state,
            dlg_phases=tuple(phases),
            dlg_running=state.dlg_running + 1,
            dlg_dialogues=state.dlg_dialogues + 1,
            dlg_slots=state.dlg_slots | (1 << index),
            dlg_entries=state.dlg_entries | (1 << index),
        ),
    )


def dialogue_steps(state: A2AState, mutation: A2AMutation) -> Iterable[tuple[str, A2AState]]:
    for index, phase in enumerate(state.dlg_phases):
        phases = list(state.dlg_phases)
        if phase == "idle":
            phases[index] = "permitted"
            yield f"dialogue attempt {index + 1} passes room permission validation before any registry mutation", replace(
                state,
                dlg_phases=tuple(phases),
            )
            phases = list(state.dlg_phases)
            phases[index] = "rejected-permission"
            yield f"dialogue attempt {index + 1} is denied by room permission and writes no registry state", replace(
                state,
                dlg_phases=tuple(phases),
            )
        elif phase == "permitted":
            label, next_state = dialogue_capacity_reserve(state, index)
            yield label, next_state
        elif phase == "reserved":
            phases = list(state.dlg_phases)
            phases[index] = "task-created"
            yield f"create_task succeeds for reserved dialogue attempt {index + 1}", replace(
                state,
                dlg_phases=tuple(phases),
            )
            phases = list(state.dlg_phases)
            if mutation == "create-task-leaks-reservation":
                phases[index] = "start-failed"
                yield f"mutation: create_task failure for dialogue attempt {index + 1} leaks its reserved dialogue and running slot", replace(
                    state,
                    dlg_phases=tuple(phases),
                )
            else:
                phases[index] = "start-failed-clean"
                yield f"create_task failure for dialogue attempt {index + 1} discards both the running slot and dialogue entry", replace(
                    state,
                    dlg_phases=tuple(phases),
                    dlg_running=state.dlg_running - 1,
                    dlg_dialogues=state.dlg_dialogues - 1,
                    dlg_slots=state.dlg_slots & ~(1 << index),
                    dlg_entries=state.dlg_entries & ~(1 << index),
                )
        elif phase == "task-created":
            phases = list(state.dlg_phases)
            phases[index] = "completed"
            yield f"dialogue task {index + 1} finishes and its done callback discards only the running slot", replace(
                state,
                dlg_phases=tuple(phases),
                dlg_running=state.dlg_running - 1,
                dlg_slots=state.dlg_slots & ~(1 << index),
            )


def pool_insert(entries: tuple[str, ...], name: str, mutation: A2AMutation) -> tuple[str, ...]:
    ordered = list(entries)
    if name in ordered:
        ordered.remove(name)
    ordered.append(name)
    if mutation != "pool-eviction-disabled":
        while len(ordered) > POOL_MAX_ENTRIES:
            ordered.pop(0)
    return tuple(ordered)


def pool_steps(state: A2AState, mutation: A2AMutation) -> Iterable[tuple[str, A2AState]]:
    for name in POOL_NAMES:
        entries = pool_insert(state.pool_entries, name, mutation)
        yield f"get or refresh pooled client {name} and apply the LRU bound", replace(
            state,
            pool_entries=entries,
        )


def a2a_steps(state: A2AState, mutation: A2AMutation) -> Iterable[tuple[str, A2AState]]:
    if state.mode == "start":
        for kind, description in (
            ("small", "a small response fits the byte and time budgets"),
            ("large", "a response body crosses the 1 MiB ceiling"),
            ("redirect", "the remote agent answers with a 3xx redirect"),
            ("slow", "chunked reads exceed the 65 second total budget"),
        ):
            yield f"begin outbound request where {description}", replace(
                state,
                mode="outbound",
                out_kind=kind,
                out_phase="open",
                out_status="redirect" if kind == "redirect" else "ok",
                out_stream_open=True,
            )
        yield "two concurrent dialogue starts arrive while four loops and 127 dialogues already exist", replace(
            state,
            mode="dialogue",
            dlg_running=INITIAL_RUNNING_LOOPS,
            dlg_dialogues=INITIAL_DIALOGUES,
        )
        yield "a two-entry A2A client pool sees repeated accesses across three agent names", replace(
            state,
            mode="pool",
        )
        return

    if state.mode == "outbound":
        yield from outbound_steps(state, mutation)
    elif state.mode == "dialogue":
        yield from dialogue_steps(state, mutation)
    elif state.mode == "pool":
        yield from pool_steps(state, mutation)


def outbound_hazards_fail_closed_with_no_stream_escape(state: A2AState) -> bool:
    if state.mode != "outbound" or state.out_kind == "small":
        return True
    if state.out_phase not in ("done", "error"):
        return True
    return (
        state.out_phase == "error"
        and state.out_error == "ssrf"
        and not state.out_stream_open
        and state.out_caller_bytes == 0
        and not state.out_caller_live_stream
    )


def outbound_callers_never_receive_excess_bytes_or_a_live_stream(state: A2AState) -> bool:
    return state.out_caller_bytes <= MAX_AGENT_RESPONSE_BYTES and not state.out_caller_live_stream


def successful_outbound_responses_are_bounded_materialized_and_closed(state: A2AState) -> bool:
    if state.mode != "outbound" or state.out_phase != "done":
        return True
    return (
        state.out_body_complete
        and state.out_caller_materialized
        and not state.out_stream_open
        and not state.out_caller_live_stream
        and state.out_elapsed <= OUTBOUND_TOTAL_TIMEOUT_SECONDS
        and state.out_caller_bytes <= MAX_AGENT_RESPONSE_BYTES
        and state.out_status != "redirect"
    )


def dialogue_registries_are_bounded_and_failed_starts_leave_no_slot(state: A2AState) -> bool:
    if state.mode != "dialogue":
        return True
    if not (state.dlg_running <= MAX_RUNNING_LOOPS and state.dlg_dialogues <= MAX_DIALOGUES):
        return False
    if state.dlg_slots & ~state.dlg_entries:
        return False
    if (
        state.dlg_running != INITIAL_RUNNING_LOOPS + state.dlg_slots.bit_count()
        or state.dlg_dialogues != INITIAL_DIALOGUES + state.dlg_entries.bit_count()
    ):
        return False
    for index, phase in enumerate(state.dlg_phases):
        bit = 1 << index
        has_slot = bool(state.dlg_slots & bit)
        has_entry = bool(state.dlg_entries & bit)
        if phase in ("idle", "permitted", "rejected-permission", "rejected-capacity", "start-failed-clean"):
            if has_slot or has_entry:
                return False
        elif phase in ("reserved", "task-created"):
            if not has_slot or not has_entry:
                return False
        elif phase == "start-failed":
            if has_slot or has_entry:
                return False
        elif phase == "completed":
            if has_slot or not has_entry:
                return False
    return True


def a2a_client_pool_never_exceeds_configured_entries(state: A2AState) -> bool:
    if state.mode != "pool":
        return True
    return len(state.pool_entries) <= POOL_MAX_ENTRIES


def fmt_a2a(state: A2AState) -> str:
    return (
        f"mode={state.mode}, out=({state.out_kind},{state.out_phase},status={state.out_status},open={state.out_stream_open},"
        f"bytes={state.out_bytes_seen},complete={state.out_body_complete},elapsed={state.out_elapsed},err={state.out_error},"
        f"caller=({state.out_caller_bytes},materialized={state.out_caller_materialized},live={state.out_caller_live_stream})), "
        f"dlg=(running={state.dlg_running},dialogues={state.dlg_dialogues},phases={state.dlg_phases},"
        f"slots={state.dlg_slots},entries={state.dlg_entries}), pool={list(state.pool_entries)}"
    )


def _a2a_check(invariant: str, predicate, mutation: A2AMutation = "none"):
    return bfs_check(
        model=A2A_MODEL if mutation == "none" else f"{A2A_MODEL}/{mutation}",
        invariant=invariant,
        initial=(A2A_INITIAL,),
        successors=lambda state: a2a_steps(state, mutation),
        holds=predicate,
    )


# ── Personal-agent owner-write boundary, atomic file edit, and MCP read ───


@dataclass(frozen=True)
class PersonalState:
    mode: str  # start / request / file / connection

    req_action: str  # install / remove
    req_origin: str  # none / loopback / hub / cross
    req_owner_header: bool
    req_local_session: bool
    req_confirm: bool
    req_seat_valid: bool
    req_phase: str  # idle / done
    req_rejected: bool
    req_write: bool

    file_parent_symlink: bool
    file_kind: str  # regular / absent / symlink / hardlink / directory / oversize / invalid-utf8
    file_editor: str  # write / noop / oversize-output
    file_phase: str  # idle / temp / done / error
    file_original: int
    file_target: int
    file_temp: bool
    file_error: str
    file_partial: bool
    file_changed: bool

    conn_regular: bool
    conn_mode_strict: bool
    conn_small: bool
    conn_loopback_url: bool
    conn_valid_schema: bool
    conn_phase: str  # idle / done
    conn_read: bool
    conn_error: bool
    conn_response_has_token: bool


PERSONAL_INITIAL = PersonalState(
    mode="start",
    req_action="install",
    req_origin="loopback",
    req_owner_header=True,
    req_local_session=True,
    req_confirm=True,
    req_seat_valid=True,
    req_phase="idle",
    req_rejected=False,
    req_write=False,
    file_parent_symlink=False,
    file_kind="regular",
    file_editor="write",
    file_phase="idle",
    file_original=1,
    file_target=1,
    file_temp=False,
    file_error="",
    file_partial=False,
    file_changed=False,
    conn_regular=True,
    conn_mode_strict=True,
    conn_small=True,
    conn_loopback_url=True,
    conn_valid_schema=True,
    conn_phase="idle",
    conn_read=False,
    conn_error=False,
    conn_response_has_token=False,
)


def request_reject_reason(state: PersonalState, mutation: PersonalMutation) -> str:
    origin_ok = state.req_origin in ("none", "loopback")
    owner_ok = state.req_owner_header
    session_ok = state.req_local_session
    seat_ok = state.req_seat_valid
    # This is the exact 075e786 boundary: install requires confirmation, remove does not yet.
    confirm_ok = state.req_confirm or state.req_action == "remove"
    if mutation == "cross-origin-write-allowed":
        origin_ok = True
    if mutation == "missing-session-write-allowed":
        session_ok = True
    if mutation == "install-confirmation-skipped":
        confirm_ok = True
    if not origin_ok or not owner_ok:
        return "owner-write boundary rejected the origin or missing owner header"
    if not session_ok:
        return "local session required"
    if not seat_ok:
        return "invalid seat id"
    if not confirm_ok:
        return "confirmation required"
    return ""


def request_steps(state: PersonalState, mutation: PersonalMutation) -> Iterable[tuple[str, PersonalState]]:
    if state.req_phase != "idle":
        return
    reason = request_reject_reason(state, mutation)
    if reason and mutation == "rejected-write-reaches-editor":
        yield f"mutation: {reason}, but the rejected request still reaches the config editor", replace(
            state,
            req_phase="done",
            req_rejected=True,
            req_write=True,
        )
    elif reason:
        yield f"request is rejected before config editing: {reason}", replace(
            state,
            req_phase="done",
            req_rejected=True,
            req_write=False,
        )
    else:
        yield f"authorized {state.req_action}-mcp request reaches the config editor", replace(
            state,
            req_phase="done",
            req_rejected=False,
            req_write=True,
        )


def file_input_unsafe(state: PersonalState) -> bool:
    return (
        state.file_parent_symlink
        or state.file_kind in ("symlink", "hardlink", "directory", "oversize", "invalid-utf8")
        or state.file_editor == "oversize-output"
    )


def file_steps(state: PersonalState, mutation: PersonalMutation) -> Iterable[tuple[str, PersonalState]]:
    if state.file_phase == "idle":
        unsafe = file_input_unsafe(state)
        if unsafe and mutation != "unsafe-target-accepted":
            yield "validateRegular or assertNoSymlinkWithin rejects the unsafe target before reading or writing it", replace(
                state,
                file_phase="error",
                file_error="unsafe-config-target",
            )
        elif state.file_editor == "noop":
            yield "the editor returns noop after validation and the atomic writer leaves the file untouched", replace(
                state,
                file_phase="done",
                file_changed=False,
            )
        else:
            yield "validation succeeds and the edit writes only to a fresh 0600 temporary file", replace(
                state,
                file_phase="temp",
                file_temp=True,
            )
        return

    if state.file_phase == "temp":
        yield "the temporary file is fsynced and atomically renamed over the target", replace(
            state,
            file_phase="done",
            file_temp=False,
            file_target=2,
            file_changed=True,
        )
        if mutation == "atomic-write-exposes-partial":
            yield "mutation: a failed rename leaves partially written bytes in the target", replace(
                state,
                file_phase="error",
                file_temp=False,
                file_error="config_write_failed",
                file_target=3,
                file_partial=True,
                file_changed=True,
            )
        else:
            yield "a write or rename failure restores the backup and leaves the original target bytes intact", replace(
                state,
                file_phase="error",
                file_temp=False,
                file_error="config_write_failed",
            )


def connection_is_safe(state: PersonalState) -> bool:
    return (
        state.conn_regular
        and state.conn_mode_strict
        and state.conn_small
        and state.conn_loopback_url
        and state.conn_valid_schema
    )


def connection_steps(state: PersonalState, mutation: PersonalMutation) -> Iterable[tuple[str, PersonalState]]:
    if state.conn_phase != "idle":
        return
    safe = connection_is_safe(state)
    if safe:
        if mutation == "mcp-token-returned":
            yield "mutation: the API response returns the connection object instead of metadata and exposes its token", replace(
                state,
                conn_phase="done",
                conn_read=True,
                conn_response_has_token=True,
            )
        else:
            yield "strict mode, size, schema, and loopback URL checks admit the MCP connection internally", replace(
                state,
                conn_phase="done",
                conn_read=True,
            )
    elif mutation == "unsafe-mcp-connection-accepted":
        yield "mutation: an unsafe or non-loopback MCP connection is accepted for config writing", replace(
            state,
            conn_phase="done",
            conn_read=True,
        )
    else:
        yield "readMcpConnection rejects the unsafe file or non-loopback URL without exposing a token", replace(
            state,
            conn_phase="done",
            conn_error=True,
        )


def personal_steps(state: PersonalState, mutation: PersonalMutation) -> Iterable[tuple[str, PersonalState]]:
    if state.mode == "start":
        for action, origin, owner, session, confirm, seat_valid in product(
            ("install", "remove"),
            ("none", "loopback", "hub", "cross"),
            (False, True),
            (False, True),
            (False, True),
            (False, True),
        ):
            yield f"a {action}-mcp request arrives with origin={origin}, owner={owner}, session={session}, confirm={confirm}, validSeat={seat_valid}", replace(
                state,
                mode="request",
                req_action=action,
                req_origin=origin,
                req_owner_header=owner,
                req_local_session=session,
                req_confirm=confirm,
                req_seat_valid=seat_valid,
            )

        file_kinds = ("regular", "absent", "symlink", "hardlink", "directory", "oversize", "invalid-utf8")
        for parent_symlink, kind, editor in product((False, True), file_kinds, ("write", "noop", "oversize-output")):
            original = 0 if kind == "absent" else 1
            yield f"atomic edit sees parentSymlink={parent_symlink}, target={kind}, editor={editor}", replace(
                state,
                mode="file",
                file_parent_symlink=parent_symlink,
                file_kind=kind,
                file_editor=editor,
                file_original=original,
                file_target=original,
            )

        for regular, strict, small, loopback, valid_schema in product((False, True), repeat=5):
            yield (
                f"mcp.json read sees regular={regular}, strictMode={strict}, small={small}, "
                f"loopbackUrl={loopback}, validSchema={valid_schema}"
            ), replace(
                state,
                mode="connection",
                conn_regular=regular,
                conn_mode_strict=strict,
                conn_small=small,
                conn_loopback_url=loopback,
                conn_valid_schema=valid_schema,
            )
        return

    if state.mode == "request":
        yield from request_steps(state, mutation)
    elif state.mode == "file":
        yield from file_steps(state, mutation)
    elif state.mode == "connection":
        yield from connection_steps(state, mutation)


def owner_write_boundary_cannot_be_crossed_for_config_writes(state: PersonalState) -> bool:
    if state.mode != "request" or not state.req_write:
        return True
    return state.req_origin in ("none", "loopback") and state.req_owner_header


def config_write_requires_local_session(state: PersonalState) -> bool:
    if state.mode != "request" or not state.req_write:
        return True
    return state.req_local_session


def config_write_inputs_match_their_action_specific_validation(state: PersonalState) -> bool:
    if state.mode != "request" or not state.req_write:
        return True
    if not state.req_seat_valid:
        return False
    return state.req_confirm or state.req_action == "remove"


def rejected_integration_requests_never_reach_config_writers(state: PersonalState) -> bool:
    return not (state.req_rejected and state.req_write)


def unsafe_config_targets_fail_closed_without_modification(state: PersonalState) -> bool:
    if state.mode != "file" or not file_input_unsafe(state) or state.file_phase not in ("done", "error"):
        return True
    return (
        state.file_phase == "error"
        and bool(state.file_error)
        and not state.file_changed
        and not state.file_partial
        and state.file_target == state.file_original
    )


def atomic_config_write_never_exposes_partial_target_bytes(state: PersonalState) -> bool:
    if state.mode != "file":
        return True
    if state.file_phase == "temp" and state.file_target != state.file_original:
        return False
    if state.file_phase == "error" and (state.file_partial or state.file_target != state.file_original):
        return False
    return True


def unsafe_mcp_connection_files_and_urls_are_rejected(state: PersonalState) -> bool:
    if state.mode != "connection" or state.conn_phase != "done":
        return True
    if state.conn_read:
        return connection_is_safe(state) and not state.conn_error
    return state.conn_error


def mcp_tokens_never_appear_in_api_response_fields(state: PersonalState) -> bool:
    return not state.conn_response_has_token


def fmt_personal(state: PersonalState) -> str:
    return (
        f"mode={state.mode}, req=({state.req_action},origin={state.req_origin},owner={state.req_owner_header},"
        f"session={state.req_local_session},confirm={state.req_confirm},seatValid={state.req_seat_valid},"
        f"rejected={state.req_rejected},write={state.req_write}), "
        f"file=(parentSymlink={state.file_parent_symlink},kind={state.file_kind},editor={state.file_editor},"
        f"phase={state.file_phase},target={state.file_target},original={state.file_original},temp={state.file_temp},"
        f"partial={state.file_partial},changed={state.file_changed},error={state.file_error}), "
        f"conn=(regular={state.conn_regular},strict={state.conn_mode_strict},small={state.conn_small},"
        f"loopback={state.conn_loopback_url},schema={state.conn_valid_schema},read={state.conn_read},"
        f"error={state.conn_error},tokenInResponse={state.conn_response_has_token})"
    )


def _personal_check(invariant: str, predicate, mutation: PersonalMutation = "none"):
    return bfs_check(
        model=PERSONAL_MODEL if mutation == "none" else f"{PERSONAL_MODEL}/{mutation}",
        invariant=invariant,
        initial=(PERSONAL_INITIAL,),
        successors=lambda state: personal_steps(state, mutation),
        holds=predicate,
    )


# ── Frontend once-only remote MCP secret and E2EE warning ─────────────────


@dataclass(frozen=True)
class SecretState:
    mode: str  # start / component
    active_room: str  # A / B
    encrypted: bool
    issued: bool
    local_secret: bool
    secret_room: str
    cache_metadata: bool
    cache_has_secret: bool
    persisted_secret: bool
    cleared: bool
    unmounted: bool
    switches: int
    render_dirty: bool
    rendered: bool
    warning_visible: bool
    visible_secret: bool


SECRET_INITIAL = SecretState(
    mode="start",
    active_room="A",
    encrypted=False,
    issued=False,
    local_secret=False,
    secret_room="",
    cache_metadata=False,
    cache_has_secret=False,
    persisted_secret=False,
    cleared=False,
    unmounted=False,
    switches=0,
    render_dirty=True,
    rendered=False,
    warning_visible=False,
    visible_secret=False,
)


def other_room(room: str) -> str:
    return "B" if room == "A" else "A"


def secret_steps(state: SecretState, mutation: SecretMutation) -> Iterable[tuple[str, SecretState]]:
    if state.mode == "start":
        for encrypted in (False, True):
            yield f"mount the remote MCP section in room A with encrypted={encrypted}", replace(
                state,
                mode="component",
                encrypted=encrypted,
                render_dirty=True,
            )
        return

    if not state.issued and not state.unmounted:
        cache_has_secret = mutation == "cache-stores-created-token"
        persisted = mutation == "secret-persisted"
        label = "issueToken stores metadata in the room query cache and the full secret only in room-bound component memory"
        if mutation == "cache-stores-created-token":
            label = "mutation: issueToken writes the created token object, including secret, into the query cache"
        elif mutation == "secret-persisted":
            label = "mutation: issueToken persists the full secret outside component memory"
        yield label, replace(
            state,
            issued=True,
            local_secret=True,
            secret_room=state.active_room,
            cache_metadata=True,
            cache_has_secret=cache_has_secret,
            persisted_secret=persisted,
            render_dirty=True,
        )

    if state.switches < 2 and not state.unmounted:
        next_room = other_room(state.active_room)
        visible_after_switch = state.local_secret and (
            state.secret_room == next_room or mutation == "secret-not-room-scoped"
        )
        yield f"switch from room {state.active_room} to room {next_room}", replace(
            state,
            active_room=next_room,
            switches=state.switches + 1,
            render_dirty=True,
            visible_secret=visible_after_switch,
        )

    if state.local_secret and state.secret_room != state.active_room:
        if mutation == "secret-not-room-scoped":
            yield "mutation: the room-change effect keeps the old secret readable across the room boundary", replace(
                state,
                render_dirty=True,
            )
        else:
            yield "the room-change effect clears the old room-bound secret from component memory", replace(
                state,
                local_secret=False,
                render_dirty=True,
            )

    if state.local_secret and not state.cleared:
        if mutation == "clear-keeps-secret":
            yield "mutation: clicking hide marks the secret cleared but keeps it readable", replace(
                state,
                cleared=True,
                render_dirty=True,
            )
        else:
            yield "clicking hide runs clearIssuedToken and erases the component-local secret", replace(
                state,
                local_secret=False,
                cleared=True,
                render_dirty=True,
            )

    if not state.unmounted:
        if mutation == "clear-keeps-secret":
            yield "mutation: component unmount leaves the once-only secret in memory", replace(
                state,
                unmounted=True,
                render_dirty=True,
            )
        else:
            yield "component unmount drops the component-local once-only secret", replace(
                state,
                local_secret=False,
                unmounted=True,
                render_dirty=True,
            )

    if state.render_dirty:
        warning_visible = state.encrypted and mutation != "encrypted-warning-missing"
        visible_secret = state.local_secret and (
            state.secret_room == state.active_room or mutation == "secret-not-room-scoped"
        )
        yield "render the remote MCP section with its derived cache, secret visibility, and E2EE warning", replace(
            state,
            render_dirty=False,
            rendered=True,
            warning_visible=warning_visible,
            visible_secret=visible_secret,
        )


def remote_mcp_list_cache_contains_metadata_but_never_full_secret(state: SecretState) -> bool:
    return not state.cache_has_secret and (not state.issued or state.cache_metadata)


def once_secret_is_readable_only_in_its_issuing_room(state: SecretState) -> bool:
    if not state.visible_secret:
        return True
    return state.secret_room == state.active_room


def hide_room_switch_or_unmount_makes_once_secret_unreadable(state: SecretState) -> bool:
    return not ((state.cleared or state.unmounted) and state.local_secret)


def encrypted_rooms_render_the_fail_closed_e2ee_warning(state: SecretState) -> bool:
    if not state.rendered or not state.encrypted:
        return True
    return state.warning_visible


def full_secret_is_never_written_to_persistent_storage(state: SecretState) -> bool:
    return not state.persisted_secret


def fmt_secret(state: SecretState) -> str:
    return (
        f"active={state.active_room}, encrypted={state.encrypted}, issued={state.issued}, "
        f"localSecret={state.local_secret}, secretRoom={state.secret_room}, cacheMetadata={state.cache_metadata}, "
        f"cacheSecret={state.cache_has_secret}, persisted={state.persisted_secret}, cleared={state.cleared}, "
        f"unmounted={state.unmounted}, switches={state.switches}, rendered={state.rendered}, "
        f"warning={state.warning_visible}, visibleSecret={state.visible_secret}"
    )


def _secret_check(invariant: str, predicate, mutation: SecretMutation = "none"):
    return bfs_check(
        model=SECRET_MODEL if mutation == "none" else f"{SECRET_MODEL}/{mutation}",
        invariant=invariant,
        initial=(SECRET_INITIAL,),
        successors=lambda state: secret_steps(state, mutation),
        holds=predicate,
    )


# ── Harness registration ───────────────────────────────────────────────────


A2A_SPECS = (
    ("3xx redirects, oversized bodies, and total timeouts fail closed with no stream escape", outbound_hazards_fail_closed_with_no_stream_escape),
    ("callers never receive more than 1 MiB or a live outbound response stream", outbound_callers_never_receive_excess_bytes_or_a_live_stream),
    ("successful outbound responses are complete, materialized, in-time, non-redirect, and closed", successful_outbound_responses_are_bounded_materialized_and_closed),
    ("dialogue registries stay bounded and failed task starts leak no pre-reserved slot", dialogue_registries_are_bounded_and_failed_starts_leave_no_slot),
    ("A2AClientPool never exceeds its configured maximum entries", a2a_client_pool_never_exceeds_configured_entries),
)

PERSONAL_SPECS = (
    ("cross-origin or missing-owner requests cannot trigger install/remove config writes", owner_write_boundary_cannot_be_crossed_for_config_writes),
    ("install/remove config writes always require a valid local session", config_write_requires_local_session),
    ("seatId validation is mandatory and install-mcp requires confirm===true in 075e786", config_write_inputs_match_their_action_specific_validation),
    ("rejected integration requests never reach atomic config writers", rejected_integration_requests_never_reach_config_writers),
    ("symlink, hardlink, non-regular, oversized, and invalid-UTF-8 targets fail closed byte-identically", unsafe_config_targets_fail_closed_without_modification),
    ("atomic config writes never expose partial target bytes even when rename or fsync fails", atomic_config_write_never_exposes_partial_target_bytes),
    ("loose-permission, malformed, oversized, or non-loopback mcp.json connections are rejected", unsafe_mcp_connection_files_and_urls_are_rejected),
    ("MCP bearer tokens never appear in API response fields", mcp_tokens_never_appear_in_api_response_fields),
)

SECRET_SPECS = (
    ("the token list cache stores metadata but never the full created secret", remote_mcp_list_cache_contains_metadata_but_never_full_secret),
    ("a once-only secret is readable only in the room that issued it", once_secret_is_readable_only_in_its_issuing_room),
    ("hide and unmount erase the once-only secret from component memory", hide_room_switch_or_unmount_makes_once_secret_unreadable),
    ("encrypted rooms render the fail-closed E2EE warning", encrypted_rooms_render_the_fail_closed_e2ee_warning),
    ("the full secret is never written to persistent storage", full_secret_is_never_written_to_persistent_storage),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_a2a_check(name, predicate), fmt_a2a, "proved")
            for name, predicate in A2A_SPECS
        ]
        checks.extend(
            (_personal_check(name, predicate), fmt_personal, "proved")
            for name, predicate in PERSONAL_SPECS
        )
        checks.extend(
            (_secret_check(name, predicate), fmt_secret, "proved")
            for name, predicate in SECRET_SPECS
        )
        return checks

    a2a_variants = (
        (
            "redirect-passed-through",
            "mutation trusting a 3xx redirect exposes a non-fail-closed outbound response",
            outbound_hazards_fail_closed_with_no_stream_escape,
        ),
        (
            "oversize-delivered",
            "mutation returning a body over 1 MiB violates the caller-visible byte ceiling",
            outbound_callers_never_receive_excess_bytes_or_a_live_stream,
        ),
        (
            "timeout-partial-success",
            "mutation converting the 65 second total timeout into partial success violates bounded completion",
            successful_outbound_responses_are_bounded_materialized_and_closed,
        ),
        (
            "create-task-leaks-reservation",
            "mutation leaking the pre-reserved slot after create_task failure corrupts dialogue capacity accounting",
            dialogue_registries_are_bounded_and_failed_starts_leave_no_slot,
        ),
        (
            "pool-eviction-disabled",
            "mutation disabling LRU eviction grows A2AClientPool past its configured maximum",
            a2a_client_pool_never_exceeds_configured_entries,
        ),
    )
    personal_variants = (
        (
            "cross-origin-write-allowed",
            "mutation admitting a cross-origin owner-write reaches personal-agent config editing",
            owner_write_boundary_cannot_be_crossed_for_config_writes,
        ),
        (
            "missing-session-write-allowed",
            "mutation bypassing requireLocalSession reaches personal-agent config editing",
            config_write_requires_local_session,
        ),
        (
            "install-confirmation-skipped",
            "mutation skipping confirm===true lets install-mcp write without explicit confirmation",
            config_write_inputs_match_their_action_specific_validation,
        ),
        (
            "rejected-write-reaches-editor",
            "mutation continuing after validation rejection lets a denied request reach the config editor",
            rejected_integration_requests_never_reach_config_writers,
        ),
        (
            "unsafe-target-accepted",
            "mutation accepting a symlink, hardlink, non-regular, oversized, or invalid-UTF-8 target reaches a non-error completion or modifies bytes",
            unsafe_config_targets_fail_closed_without_modification,
        ),
        (
            "atomic-write-exposes-partial",
            "mutation leaving partial target bytes after a write failure breaks atomic-edit rollback",
            atomic_config_write_never_exposes_partial_target_bytes,
        ),
        (
            "unsafe-mcp-connection-accepted",
            "mutation accepting an unsafe or non-loopback mcp.json connection weakens the local config-write input boundary",
            unsafe_mcp_connection_files_and_urls_are_rejected,
        ),
        (
            "mcp-token-returned",
            "mutation returning the connection object rather than response metadata exposes the MCP bearer token",
            mcp_tokens_never_appear_in_api_response_fields,
        ),
    )
    secret_variants = (
        (
            "cache-stores-created-token",
            "mutation writing the created token object into query cache exposes the full secret beyond one-time memory",
            remote_mcp_list_cache_contains_metadata_but_never_full_secret,
        ),
        (
            "secret-not-room-scoped",
            "mutation dropping the room binding displays the old secret after a room switch",
            once_secret_is_readable_only_in_its_issuing_room,
        ),
        (
            "clear-keeps-secret",
            "mutation keeping state after hide or unmount leaves the once-only secret readable",
            hide_room_switch_or_unmount_makes_once_secret_unreadable,
        ),
        (
            "encrypted-warning-missing",
            "mutation omitting the encrypted-room warning misleads users about what a remote agent can read",
            encrypted_rooms_render_the_fail_closed_e2ee_warning,
        ),
        (
            "secret-persisted",
            "mutation persisting the full secret violates the memory-only once-only boundary",
            full_secret_is_never_written_to_persistent_storage,
        ),
    )

    checks = []
    for mutation, invariant, predicate in a2a_variants:
        checks.append((_a2a_check(invariant, predicate, mutation), fmt_a2a, "counterexample"))
    for mutation, invariant, predicate in personal_variants:
        checks.append((_personal_check(invariant, predicate, mutation), fmt_personal, "counterexample"))
    for mutation, invariant, predicate in secret_variants:
        checks.append((_secret_check(invariant, predicate, mutation), fmt_secret, "counterexample"))
    return checks
