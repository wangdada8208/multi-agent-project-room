"""Model 32 — HelperDevice→Room lock order, bounded Hub HTTP/shutdown hygiene, and frontend account/snippet isolation.

Grounding (real code, origin/main 83dc628):

- ``create_seat`` and ``revoke_helper`` both enter
  ``_lock_helper_for_seat_lifecycle`` before any room lifecycle work.  On
  PostgreSQL that helper row read is ``SELECT ... FOR UPDATE`` with
  ``populate_existing=True``.  ``create_seat`` rejects a missing or revoked
  freshly-read helper before taking the room lock; ``revoke_helper`` scans live
  seats in ascending room order while it holds the helper row and then retires
  those seats through the room lifecycle lock.  ``remove_seat_by_human`` takes
  only the room lifecycle lock because it does not create helper authorization.
  See ``backend/app/helper/service_common.py``, ``backend/app/helper/service.py``,
  and ``backend/app/helper/service_seats.py``.
- Hub requests are built by ``hubRequestInit``: caller signals and lifetime are
  combined with ``AbortSignal.timeout`` and redirects are hard errors.  Hub JSON
  bodies are streamed with a 1 MiB cumulative cap; a declared over-cap length is
  rejected before streaming, an observed over-cap stream cancels the reader, and
  status-only responses are cancelled through ``closeResponseBody``.  Member
  shutdown clears expiry, history, and peer intervals before stopping external
  entry points.  Diagnostics redact helper/pairing/join token shapes, bare
  64-character hex tokens, and sensitive assignment values.  See
  ``workers/xmtp-member/src/hubHttp.ts``, ``runtime/process.ts``,
  ``runtime/roomConnection.ts``, ``runtime/startMember.ts``, and
  ``diagnostics.ts``.
- ``appQueryClient`` subscribes to the auth store and synchronously clears the
  shared query cache when the authenticated user id changes.  The local-helper
  snippet parser accepts only the expected integration key, whitelisted enum
  values, non-empty required strings, and placeholder-redacted snippet content;
  token-shaped hex, local home paths, and non-placeholder Bearer tokens are
  rejected before a snippet can render or be copied.  ``LocalAgentSection``
  invalidates old snippet requests both by component unmount and by a monotonic
  request version.  See ``frontend/src/lib/appQueryClient.tsx``,
  ``frontend/src/lib/localHelper.ts``, and
  ``frontend/src/components/agents/LocalAgentSection.tsx``.

Finite scope and honesty boundary: three orthogonal machines avoid a product of
unrelated state.  The helper machine is a disjoint union of (a) a pure
PostgreSQL row-lock interleaving used for wait-cycle/order facts and (b) a READ
COMMITTED visibility race used for seat/permission facts.  The lock scenario is
one in which the ordered revoke scan returned seats in both rooms A and B; the
ticket-bearing create path is collapsed because its HelperCode lock is acquired
after HelperDevice and before Room, so it cannot change the HelperDevice/Room
wait direction or the revocation visibility result.  In the visibility
machine, a normally locked ``create_seat`` is collapsed to its helper-row
serialization point: this is not an extra atomicity assumption, because the
real transaction holds that row until commit or rollback, so ``revoke_helper``
can observe only the serialized before/after outcome.  Uncommitted writes are
represented explicitly only in the mutation that removes that helper-row lock.
Room-lock waiting and release order are proved in the separate lock machine;
the visibility machine does not claim to model unrelated infrastructure failure
or crash recovery.  Permission rows are scoped to agent identities whose only
live seats in the room belong to the target helper; the shared-permission count
for agents with other live seats is already Model 31's subject.

The Hub machine is a disjoint union of representative response shapes, one
member shutdown, and representative diagnostic secret shapes.  The byte cap is
modeled at chunk granularity; the model does not claim that a single network
implementation cannot materialize one large chunk transiently, only that the
client never retains or accepts an unbounded cumulative body.  Redirect leakage
is modeled at the fetch boundary: a followed redirect is the point at which the
original Authorization/Helper credentials would leave the Hub origin.

The frontend machine is a disjoint union of cache ownership transitions,
representative malformed snippet payloads, and a two-request component race.
The query-cache machine models the synchronous auth-store subscriber boundary,
cache entries visible at that boundary, and one worst-case in-flight account-A
query completion after the transition.  A completion before the transition is
equivalent to a pre-existing cache entry because ``clear()`` destroys the query
objects and removes their cache entries.  The snippet machine is a
client-boundary model, not a proof about a malicious helper's internal execution.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

HelperMutation = Literal[
    "none",
    "create-reverses-room-helper-order",
    "create-skips-helper-lock",
    "create-skips-revoked-recheck",
    "revoke-scan-outside-helper-lock",
    "retire-leaves-permissions",
]
HubMutation = Literal[
    "none",
    "redirect-passed-through",
    "timeout-signal-missing",
    "oversize-response-buffered",
    "status-body-left-open",
    "shutdown-skips-peer-timer",
    "diagnostic-helper-token-missing",
    "diagnostic-hex-redaction-missing",
    "diagnostic-secret-assignment-missing",
]
FrontendMutation = Literal[
    "none",
    "account-switch-skips-cache-clear",
    "hex-redaction-missing",
    "path-redaction-missing",
    "bearer-redaction-missing",
    "wrong-key-or-enum-accepted",
    "stale-version-guard-missing",
]

HELPER_MODEL = "helper-revoke-create-canonical-lock-order"
HUB_MODEL = "helper-hub-http-bounds-and-shutdown-hygiene"
FRONTEND_MODEL = "frontend-query-isolation-and-snippet-redaction-boundary"


# ── HelperDevice → Room canonical lock order and revoke/create visibility ───


LOCK_RANK = {
    "helper": 0,
    "room:a": 10,
    "room:b": 11,
}


@dataclass(frozen=True)
class HelperTxn:
    name: str
    sequence: tuple[str, ...]
    pos: int = 0
    held: tuple[str, ...] = ()
    waiting: str = ""
    done: bool = False
    highest_rank: int = -1
    order_error: bool = False


@dataclass(frozen=True)
class HelperState:
    mode: str  # start / lock / race
    txns: tuple[HelperTxn, ...] = ()

    # READ COMMITTED visibility race.  The new seat is the one create_seat is
    # trying to add; the old seat gives remove_seat real work in the same room.
    create_stage: str = "idle"  # idle / uncommitted / committed / rejected
    create_used_helper_lock: bool = False
    create_fresh_recheck: bool = False
    create_committed_after_revoke: bool = False
    seat_new_uncommitted: bool = False
    revoke_stage: str = "idle"  # idle / scanned / committed
    revoke_scan_new: bool = False
    revoke_scan_old: bool = False
    remove_done: bool = False
    helper_revoked: bool = False
    seat_new_live: bool = False
    seat_old_live: bool = True
    perm_new: bool = False
    perm_old: bool = True


HELPER_INITIAL = HelperState(mode="start")


def _helper_lock_txns(mutation: HelperMutation) -> tuple[HelperTxn, HelperTxn, HelperTxn]:
    if mutation == "create-reverses-room-helper-order":
        create_sequence = ("room:a", "helper")
    elif mutation == "create-skips-helper-lock":
        create_sequence = ("room:a",)
    else:
        create_sequence = ("helper", "room:a")
    return (
        HelperTxn("create_seat", create_sequence),
        HelperTxn("revoke_helper", ("helper", "room:a", "room:b")),
        HelperTxn("remove_seat", ("room:b",)),
    )


def _replace_txn(state: HelperState, index: int, txn: HelperTxn) -> HelperState:
    return replace(state, txns=state.txns[:index] + (txn,) + state.txns[index + 1:])


def _lock_holder(txns: tuple[HelperTxn, ...], resource: str) -> int | None:
    for index, txn in enumerate(txns):
        if resource in txn.held:
            return index
    return None


def helper_lock_steps(state: HelperState) -> Iterable[tuple[str, HelperState]]:
    for index, txn in enumerate(state.txns):
        if txn.done:
            continue
        if txn.pos >= len(txn.sequence):
            yield f"{txn.name} commits and atomically releases its row locks", _replace_txn(
                state,
                index,
                replace(txn, held=(), waiting="", done=True),
            )
            continue

        resource = txn.sequence[txn.pos]
        holder = _lock_holder(state.txns, resource)
        if holder is not None and holder != index:
            if txn.waiting != resource:
                yield f"{txn.name} waits for {resource} held by {state.txns[holder].name}", _replace_txn(
                    state,
                    index,
                    replace(txn, waiting=resource),
                )
            continue

        rank = LOCK_RANK[resource]
        order_error = txn.order_error or rank < txn.highest_rank
        next_txn = replace(
            txn,
            pos=txn.pos + 1,
            held=txn.held + (resource,),
            waiting="",
            highest_rank=max(txn.highest_rank, rank),
            order_error=order_error,
        )
        yield f"{txn.name} acquires {resource}", _replace_txn(state, index, next_txn)


def helper_race_steps(state: HelperState, mutation: HelperMutation) -> Iterable[tuple[str, HelperState]]:
    if state.create_stage == "idle":
        if mutation == "create-skips-helper-lock":
            yield "mutation: create_seat starts seat and permission writes without the HelperDevice row lock", replace(
                state,
                create_stage="uncommitted",
                seat_new_uncommitted=True,
            )
        else:
            scan_serializes = mutation != "revoke-scan-outside-helper-lock"
            blocked_by_revoke = state.revoke_stage == "scanned" and scan_serializes
            if not blocked_by_revoke:
                fresh_recheck = mutation != "create-skips-revoked-recheck"
                if state.helper_revoked and fresh_recheck:
                    yield "create_seat rereads HelperDevice with populate_existing inside the row lock and rejects the revoked helper", replace(
                        state,
                        create_stage="rejected",
                        create_used_helper_lock=True,
                        create_fresh_recheck=True,
                    )
                else:
                    action = "create_seat passes the locked fresh revoked_at recheck and commits seat plus permission"
                    if mutation == "create-skips-revoked-recheck":
                        action = "mutation: create_seat uses its stale pre-revocation authentication state without the locked revoked_at recheck"
                    yield action, replace(
                        state,
                        create_stage="committed",
                        create_used_helper_lock=True,
                        create_fresh_recheck=fresh_recheck,
                        create_committed_after_revoke=state.helper_revoked,
                        seat_new_live=True,
                        perm_new=True,
                    )
    elif state.create_stage == "uncommitted":
        if state.helper_revoked:
            yield "even without the row lock, the final fresh recheck rolls back the uncommitted seat write after revocation", replace(
                state,
                create_stage="rejected",
                create_fresh_recheck=True,
                seat_new_uncommitted=False,
            )
        else:
            yield "the unlocked create_seat transaction commits its previously invisible seat and permission writes", replace(
                state,
                create_stage="committed",
                create_used_helper_lock=False,
                create_fresh_recheck=True,
                create_committed_after_revoke=False,
                seat_new_uncommitted=False,
                seat_new_live=True,
                perm_new=True,
            )

    if state.revoke_stage == "idle":
        yield "revoke_helper holds the HelperDevice row and takes one READ COMMITTED scan of committed live seats", replace(
            state,
            revoke_stage="scanned",
            revoke_scan_new=state.seat_new_live,
            revoke_scan_old=state.seat_old_live,
        )
    elif state.revoke_stage == "scanned":
        clear_permissions = mutation != "retire-leaves-permissions"
        action = "revoke_helper retires every scanned seat in ascending room order and commits revocation plus cleanup atomically"
        if not clear_permissions:
            action = "mutation: revoke_helper removes scanned seats but leaves their RoomPermission rows behind"
        yield action, replace(
            state,
            revoke_stage="committed",
            helper_revoked=True,
            seat_new_live=False if state.revoke_scan_new else state.seat_new_live,
            seat_old_live=False if state.revoke_scan_old else state.seat_old_live,
            perm_new=False if state.revoke_scan_new and clear_permissions else state.perm_new,
            perm_old=False if state.revoke_scan_old and clear_permissions else state.perm_old,
        )

    if not state.remove_done:
        if state.seat_old_live:
            yield "remove_seat retires the pre-existing seat through the room lifecycle lock and releases its permission", replace(
                state,
                remove_done=True,
                seat_old_live=False,
                perm_old=False,
            )
        else:
            yield "remove_seat observes that the pre-existing seat is already retired", replace(state, remove_done=True)


def helper_steps(state: HelperState, mutation: HelperMutation) -> Iterable[tuple[str, HelperState]]:
    if state.mode == "start":
        yield "enter PostgreSQL HelperDevice/Room row-lock interleaving", replace(
            state,
            mode="lock",
            txns=_helper_lock_txns(mutation),
        )
        yield "enter READ COMMITTED create/revoke/remove visibility race", replace(state, mode="race")
        return
    if state.mode == "lock":
        yield from helper_lock_steps(state)
        return
    yield from helper_race_steps(state, mutation)


def _wait_target(txns: tuple[HelperTxn, ...], index: int) -> int | None:
    resource = txns[index].waiting
    if not resource:
        return None
    return _lock_holder(txns, resource)


def helper_lock_waits_never_form_a_cycle(state: HelperState) -> bool:
    if state.mode != "lock":
        return True
    for start in range(len(state.txns)):
        seen: set[int] = set()
        current: int | None = start
        while current is not None and current not in seen:
            seen.add(current)
            current = _wait_target(state.txns, current)
        if current == start:
            return False
    return True


def helper_lock_acquisitions_follow_canonical_order(state: HelperState) -> bool:
    if state.mode != "lock":
        return True
    return all(not txn.order_error for txn in state.txns)


def create_and_revoke_never_hold_room_without_helper(state: HelperState) -> bool:
    if state.mode != "lock":
        return True
    for txn in state.txns:
        if txn.name not in ("create_seat", "revoke_helper"):
            continue
        if any(resource.startswith("room:") for resource in txn.held) and "helper" not in txn.held:
            return False
    return True


def successful_create_uses_locked_fresh_helper_row(state: HelperState) -> bool:
    if state.mode != "race" or state.create_stage != "committed":
        return True
    return state.create_used_helper_lock and state.create_fresh_recheck


def successful_create_never_commits_after_revocation(state: HelperState) -> bool:
    if state.mode != "race":
        return True
    return not state.create_committed_after_revoke


def committed_revocation_leaves_no_live_helper_seat(state: HelperState) -> bool:
    if state.mode != "race" or state.revoke_stage != "committed":
        return True
    return not state.seat_new_live and not state.seat_old_live


def committed_revocation_leaves_no_helper_room_permission(state: HelperState) -> bool:
    if state.mode != "race" or state.revoke_stage != "committed":
        return True
    return not state.perm_new and not state.perm_old


def fmt_helper(state: HelperState) -> str:
    if state.mode == "lock":
        txns = "; ".join(
            f"{txn.name}(pos={txn.pos}, held={txn.held}, wait={txn.waiting or '-'}, done={txn.done}, orderErr={txn.order_error})"
            for txn in state.txns
        )
        return f"mode=lock, {txns}"
    if state.mode == "race":
        return (
            f"mode=race, create={state.create_stage}/locked={state.create_used_helper_lock}/fresh={state.create_fresh_recheck}, "
            f"revoke={state.revoke_stage}/scan=({state.revoke_scan_new},{state.revoke_scan_old}), revoked={state.helper_revoked}, "
            f"new=(uncommitted={state.seat_new_uncommitted},live={state.seat_new_live},perm={state.perm_new}), "
            f"old=(live={state.seat_old_live},perm={state.perm_old}), removeDone={state.remove_done}"
        )
    return f"mode={state.mode}"


# ── Hub HTTP bounds, member shutdown, and diagnostic redaction ──────────────


HUB_MAX = 1024 * 1024
HTTP_CHUNKS = {
    "small-declared": (600_000, 400_000),
    "declared-oversize": (600_000, 600_000),
    "missing-oversize": (600_000, 500_000),
    "undersized-oversize": (600_000, 500_000),
    "status-only": (),
    "redirect": (),
}
HTTP_DECLARED = {
    "small-declared": 1_000_000,
    "declared-oversize": HUB_MAX + 1,
    "missing-oversize": -1,
    "undersized-oversize": 1_000,
    "status-only": 0,
    "redirect": 0,
}


@dataclass(frozen=True)
class HubState:
    mode: str  # start / http / shutdown / diagnostics

    http_shape: str = ""
    http_phase: str = "idle"  # idle / requesting / headers / reading / terminal
    timeout_armed: bool = False
    redirect_error: bool = True
    redirect_followed: bool = False
    token_leaked: bool = False
    headers_received: bool = False
    declared_bytes: int = -1
    stream_read_started: bool = False
    chunk_index: int = 0
    streamed_bytes: int = 0
    retained_bytes: int = 0
    overflow_encountered: bool = False
    body_cancelled: bool = False
    reader_lock_released: bool = False
    outcome: str = "none"  # none / accepted / rejected / closed / timeout

    peer_present: bool = True
    expiry_timer_active: bool = True
    history_timer_active: bool = True
    peer_timer_active: bool = True
    shutdown_phase: str = "idle"  # idle / stopped
    shutdown_calls: int = 0

    diagnostic_shape: str = ""
    diagnostic_written: bool = False
    diagnostic_helper_leaked: bool = False
    diagnostic_hex_leaked: bool = False
    diagnostic_secret_assignment_leaked: bool = False


HUB_INITIAL = HubState(mode="start")


def hub_steps(state: HubState, mutation: HubMutation) -> Iterable[tuple[str, HubState]]:
    if state.mode == "start":
        for shape in HTTP_CHUNKS:
            yield f"enter Hub response shape {shape}", replace(state, mode="http", http_shape=shape)
        for peer_present in (True, False):
            yield f"enter member shutdown with peerTimer present={peer_present}", replace(
                state,
                mode="shutdown",
                peer_present=peer_present,
                peer_timer_active=peer_present,
            )
        for shape in ("mhp-helper-token", "mpc-pairing-token", "mjt-join-token", "bare-64-hex", "secret-assignment", "clean"):
            yield f"enter diagnostic input shape {shape}", replace(state, mode="diagnostics", diagnostic_shape=shape)
        return

    if state.mode == "http":
        if state.http_phase == "idle":
            timeout_armed = mutation != "timeout-signal-missing"
            redirect_error = mutation != "redirect-passed-through"
            action = "hubRequestInit combines caller/lifetime signals with AbortSignal.timeout and forces redirect:error"
            if not timeout_armed:
                action = "mutation: hubRequestInit omits the timeout signal"
            elif not redirect_error:
                action = "mutation: hubRequestInit allows redirects to pass through"
            yield action, replace(
                state,
                http_phase="requesting",
                timeout_armed=timeout_armed,
                redirect_error=redirect_error,
            )
            return

        if state.http_phase in ("requesting", "headers", "reading") and state.timeout_armed:
            yield "the composed timeout aborts the Hub request and releases its body resources", replace(
                state,
                http_phase="terminal",
                outcome="timeout",
                body_cancelled=True,
                reader_lock_released=True,
            )

        if state.http_shape == "redirect" and state.http_phase == "requesting":
            if state.redirect_error:
                yield "fetch rejects the redirect before any cross-origin follow", replace(
                    state,
                    http_phase="terminal",
                    outcome="rejected",
                )
            else:
                yield "mutation: the redirect is followed and helper credentials reach the third-party endpoint", replace(
                    state,
                    http_phase="terminal",
                    outcome="accepted",
                    redirect_followed=True,
                    token_leaked=True,
                )
            return

        if state.http_shape != "redirect" and state.http_phase == "requesting":
            yield "the Hub response headers arrive", replace(
                state,
                http_phase="headers",
                headers_received=True,
                declared_bytes=HTTP_DECLARED[state.http_shape],
            )
            return

        if state.http_phase == "headers":
            if state.http_shape == "status-only":
                closes = mutation != "status-body-left-open"
                action = (
                    "closeResponseBody cancels the intentionally unread status-only response body"
                    if closes
                    else "mutation: the status-only response body is left open"
                )
                yield action, replace(
                    state,
                    http_phase="terminal",
                    outcome="closed",
                    body_cancelled=closes,
                )
                return
            declared_over_cap = state.declared_bytes > HUB_MAX
            if declared_over_cap and mutation != "oversize-response-buffered":
                yield "the declared Content-Length already exceeds 1 MiB, so the body is cancelled before streaming", replace(
                    state,
                    http_phase="terminal",
                    outcome="rejected",
                    body_cancelled=True,
                    reader_lock_released=True,
                )
                return
            yield "streaming begins with an empty cumulative retained buffer", replace(
                state,
                http_phase="reading",
                stream_read_started=True,
            )
            return

        if state.http_phase == "reading":
            chunks = HTTP_CHUNKS[state.http_shape]
            if state.chunk_index < len(chunks):
                size = chunks[state.chunk_index]
                next_streamed = state.streamed_bytes + size
                overflows = next_streamed > HUB_MAX
                if overflows and mutation != "oversize-response-buffered":
                    yield "the cumulative stream exceeds 1 MiB, so reader.cancel rejects it before the chunk is retained", replace(
                        state,
                        http_phase="terminal",
                        outcome="rejected",
                        chunk_index=state.chunk_index + 1,
                        streamed_bytes=next_streamed,
                        overflow_encountered=True,
                        body_cancelled=True,
                        reader_lock_released=True,
                    )
                    return
                action = "a response chunk is retained inside the cumulative 1 MiB bound"
                if overflows:
                    action = "mutation: an over-cap response chunk is appended to the in-memory buffer"
                yield action, replace(
                    state,
                    chunk_index=state.chunk_index + 1,
                    streamed_bytes=next_streamed,
                    retained_bytes=state.retained_bytes + size,
                    overflow_encountered=state.overflow_encountered or overflows,
                )
                return
            yield "the bounded response body reaches EOF and JSON parsing may succeed", replace(
                state,
                http_phase="terminal",
                outcome="accepted",
                reader_lock_released=True,
            )
        return

    if state.mode == "shutdown":
        if state.shutdown_phase == "idle":
            clear_peer = mutation != "shutdown-skips-peer-timer"
            action = "createMemberShutdown marks stopping and synchronously clears expiry, history, and peer intervals"
            if not clear_peer:
                action = "mutation: createMemberShutdown omits clearInterval(deps.peerTimer)"
            yield action, replace(
                state,
                shutdown_phase="stopped",
                shutdown_calls=1,
                expiry_timer_active=False,
                history_timer_active=False,
                peer_timer_active=state.peer_timer_active and not clear_peer,
            )
            return
        if state.shutdown_calls == 1:
            yield "a second shutdown invocation returns immediately because the lease is already stopping", replace(
                state,
                shutdown_calls=2,
            )
        return

    if state.mode == "diagnostics" and not state.diagnostic_written:
        helper_leak = (
            state.diagnostic_shape in ("mhp-helper-token", "mpc-pairing-token", "mjt-join-token")
            and mutation == "diagnostic-helper-token-missing"
        )
        hex_leak = state.diagnostic_shape == "bare-64-hex" and mutation == "diagnostic-hex-redaction-missing"
        secret_leak = state.diagnostic_shape == "secret-assignment" and mutation == "diagnostic-secret-assignment-missing"
        action = "appendDiagnosticEvent redacts helper tokens, bare hex, and secret assignments before writing JSONL"
        if helper_leak:
            action = "mutation: diagnostics omit helper-token redaction"
        elif hex_leak:
            action = "mutation: diagnostics omit bare 64-character hex redaction"
        elif secret_leak:
            action = "mutation: diagnostics omit secret assignment redaction"
        yield action, replace(
            state,
            diagnostic_written=True,
            diagnostic_helper_leaked=helper_leak,
            diagnostic_hex_leaked=hex_leak,
            diagnostic_secret_assignment_leaked=secret_leak,
        )


def redirects_never_forward_helper_credentials(state: HubState) -> bool:
    if state.mode != "http":
        return True
    return not state.redirect_followed and not state.token_leaked


def inflight_hub_requests_always_have_a_timeout(state: HubState) -> bool:
    if state.mode != "http" or state.http_phase not in ("requesting", "headers", "reading"):
        return True
    return state.timeout_armed


def declared_oversize_responses_never_enter_the_streaming_reader(state: HubState) -> bool:
    if state.mode != "http" or state.http_shape != "declared-oversize" or not state.headers_received:
        return True
    if state.stream_read_started or state.outcome == "accepted":
        return False
    if state.http_phase == "terminal":
        return state.outcome in ("rejected", "timeout")
    return True


def retained_hub_response_bytes_never_exceed_one_mib(state: HubState) -> bool:
    if state.mode != "http":
        return True
    return state.retained_bytes <= HUB_MAX


def stream_overflow_is_cancelled_and_never_accepted(state: HubState) -> bool:
    if state.mode != "http" or not state.overflow_encountered:
        return True
    return state.body_cancelled and state.outcome != "accepted"


def status_only_hub_response_bodies_are_closed(state: HubState) -> bool:
    if state.mode != "http" or state.http_shape != "status-only" or state.http_phase != "terminal":
        return True
    return state.body_cancelled


def terminal_streaming_reader_locks_are_released(state: HubState) -> bool:
    if state.mode != "http" or not state.stream_read_started or state.http_phase != "terminal":
        return True
    return state.reader_lock_released


def completed_member_shutdown_clears_every_periodic_timer(state: HubState) -> bool:
    if state.mode != "shutdown" or state.shutdown_phase != "stopped":
        return True
    return (
        not state.expiry_timer_active
        and not state.history_timer_active
        and (not state.peer_present or not state.peer_timer_active)
    )


def diagnostics_never_emit_helper_token_shapes(state: HubState) -> bool:
    if state.mode != "diagnostics" or not state.diagnostic_written:
        return True
    return not state.diagnostic_helper_leaked


def diagnostics_never_emit_bare_64_hex_tokens(state: HubState) -> bool:
    if state.mode != "diagnostics" or not state.diagnostic_written:
        return True
    return not state.diagnostic_hex_leaked


def diagnostics_never_emit_secret_assignment_values(state: HubState) -> bool:
    if state.mode != "diagnostics" or not state.diagnostic_written:
        return True
    return not state.diagnostic_secret_assignment_leaked


def fmt_hub(state: HubState) -> str:
    if state.mode == "http":
        return (
            f"mode=http, shape={state.http_shape}, phase={state.http_phase}, timeout={state.timeout_armed}, "
            f"redirectError={state.redirect_error}, followed={state.redirect_followed}, leaked={state.token_leaked}, "
            f"declared={state.declared_bytes}, streamed={state.streamed_bytes}, retained={state.retained_bytes}, "
            f"overflow={state.overflow_encountered}, cancelled={state.body_cancelled}, outcome={state.outcome}"
        )
    if state.mode == "shutdown":
        return (
            f"mode=shutdown, phase={state.shutdown_phase}, expiry={state.expiry_timer_active}, "
            f"history={state.history_timer_active}, peerPresent={state.peer_present}, peer={state.peer_timer_active}, calls={state.shutdown_calls}"
        )
    if state.mode == "diagnostics":
        return (
            f"mode=diagnostics, shape={state.diagnostic_shape}, written={state.diagnostic_written}, "
            f"helperLeak={state.diagnostic_helper_leaked}, hexLeak={state.diagnostic_hex_leaked}, secretLeak={state.diagnostic_secret_assignment_leaked}"
        )
    return f"mode={state.mode}"


# ── Frontend account-cache isolation, snippet redaction, and async guards ───


@dataclass(frozen=True)
class FrontendState:
    mode: str  # start / query / snippet / component

    query_event: str = "none"  # logout / 401 / switch-b / refresh-a
    query_seeded: bool = False
    query_event_done: bool = False
    query_read_done: bool = False
    auth_user: str = "A"  # A / B / none
    cache_owner: str = "A"
    cache_a: bool = False
    cache_b: bool = False
    query_read_value: str = "none"  # none / empty / A / B
    query_inflight_a: bool = False
    query_inflight_done: bool = False
    query_inflight_destroyed: bool = False

    snippet_shape: str = ""
    snippet_parsed: bool = False
    snippet_visible_or_stored: bool = False
    snippet_has_hex: bool = False
    snippet_has_local_path: bool = False
    snippet_has_real_bearer: bool = False
    snippet_key_or_enum_invalid: bool = False

    component_mounted: bool = True
    component_version: int = 0
    request1_state: str = "idle"  # idle / inflight / done
    request2_state: str = "idle"
    request1_version: int = -1
    request2_version: int = -1
    panel_state: str = "idle"
    stale_write: bool = False
    unmounted_write: bool = False


FRONTEND_INITIAL = FrontendState(mode="start")


def frontend_query_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    if not state.query_seeded:
        yield "account A populates the shared React Query cache", replace(
            state,
            query_seeded=True,
            cache_a=True,
            query_inflight_a=True,
        )
        return
    if not state.query_event_done:
        event = state.query_event
        next_auth = {
            "logout": "none",
            "401": "none",
            "switch-b": "B",
            "refresh-a": "A",
        }[event]
        clear_enabled = mutation != "account-switch-skips-cache-clear"
        clears = event != "refresh-a" and clear_enabled
        action = {
            "logout": "logout synchronously notifies the auth-store subscriber",
            "401": "a 401 invalidates the session and synchronously notifies the auth-store subscriber",
            "switch-b": "switching to account B synchronously notifies the auth-store subscriber",
            "refresh-a": "account A refreshes its token without changing the authenticated user id",
        }[event]
        if event != "refresh-a" and not clear_enabled:
            action = "mutation: the account transition does not clear appQueryClient"
        yield action, replace(
            state,
            query_event_done=True,
            auth_user=next_auth,
            cache_owner=next_auth,
            cache_a=state.cache_a and not clears,
            cache_b=state.cache_b and not clears,
            query_inflight_destroyed=state.query_inflight_destroyed or clears,
        )
        return
    if state.query_inflight_a and not state.query_inflight_done:
        writes_after_clear = not state.query_inflight_destroyed
        yield "the in-flight account A query resolves after the auth transition; destroyed queries cannot re-enter the cache", replace(
            state,
            query_inflight_done=True,
            cache_a=state.cache_a or writes_after_clear,
        )
        return
    if not state.query_read_done:
        value = "A" if state.cache_a else ("B" if state.cache_b else "empty")
        yield "a post-transition cache read observes the shared query cache", replace(
            state,
            query_read_done=True,
            query_read_value=value,
        )


def frontend_snippet_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    if state.snippet_parsed:
        return
    shape = state.snippet_shape
    has_hex = shape == "hex64"
    has_path = shape in ("home-path", "windows-path")
    has_bearer = shape == "real-bearer"
    key_or_enum_invalid = shape in ("wrong-key", "bad-enum")

    hex_check = mutation != "hex-redaction-missing"
    path_check = mutation != "path-redaction-missing"
    bearer_check = mutation != "bearer-redaction-missing"
    schema_check = mutation != "wrong-key-or-enum-accepted"

    forbidden_detected = (
        (has_hex and hex_check)
        or (has_path and path_check)
        or (has_bearer and bearer_check)
        or (key_or_enum_invalid and schema_check)
    )
    accepted = not forbidden_detected
    action = "parseAgentIntegrationSnippet accepts only the expected key, whitelisted enums, and redacted placeholder content"
    if has_hex and not hex_check:
        action = "mutation: the 64-character hex check is missing"
    elif has_path and not path_check:
        action = "mutation: the local home-path check is missing"
    elif has_bearer and not bearer_check:
        action = "mutation: the non-placeholder Bearer check is missing"
    elif key_or_enum_invalid and not schema_check:
        action = "mutation: wrong integration keys and non-whitelisted enum values are accepted"
    yield action, replace(
        state,
        snippet_parsed=True,
        snippet_visible_or_stored=accepted,
        snippet_has_hex=has_hex,
        snippet_has_local_path=has_path,
        snippet_has_real_bearer=has_bearer,
        snippet_key_or_enum_invalid=key_or_enum_invalid,
    )


def _complete_component_request(state: FrontendState, request: int, mutation: FrontendMutation) -> FrontendState:
    version = state.request1_version if request == 1 else state.request2_version
    result = "ready-first" if request == 1 else "ready-latest"
    guard_version = mutation != "stale-version-guard-missing"
    version_matches = state.component_version == version
    may_write = state.component_mounted and (version_matches or not guard_version)
    stale = not version_matches
    unmounted = not state.component_mounted
    next_state = replace(
        state,
        panel_state=result if may_write else state.panel_state,
        stale_write=state.stale_write or (may_write and stale),
        unmounted_write=state.unmounted_write or (may_write and unmounted),
    )
    if request == 1:
        return replace(next_state, request1_state="done")
    return replace(next_state, request2_state="done")


def frontend_component_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    if state.request1_state == "idle" and state.component_mounted:
        yield "the first snippet click increments requestVersionRef and starts request 1", replace(
            state,
            component_version=1,
            request1_state="inflight",
            request1_version=1,
            panel_state="loading",
        )
        return
    if state.request1_state == "inflight" and state.request2_state == "idle" and state.component_mounted:
        yield "a concurrent second click increments requestVersionRef and starts request 2", replace(
            state,
            component_version=2,
            request2_state="inflight",
            request2_version=2,
        )
    if state.request1_state == "inflight":
        before = _complete_component_request(state, 1, mutation)
        action = "request 1 returns and the mounted/version guard decides whether it may write"
        if mutation == "stale-version-guard-missing":
            action = "mutation: request 1 returns with the requestVersionRef stale guard removed"
        yield action, before
    if state.request2_state == "inflight":
        before = _complete_component_request(state, 2, mutation)
        action = "request 2 returns and the mounted/version guard decides whether it may write"
        if mutation == "stale-version-guard-missing":
            action = "mutation: request 2 returns with the requestVersionRef stale guard removed"
        yield action, before
    if state.component_mounted and state.request1_state != "idle":
        yield "the component unmounts, clears mountedRef, and increments requestVersionRef", replace(
            state,
            component_mounted=False,
            component_version=state.component_version + 1,
        )


def frontend_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    if state.mode == "start":
        for event in ("switch-b", "logout", "401", "refresh-a"):
            yield f"enter query-cache auth transition {event}", replace(state, mode="query", query_event=event)
        for shape in ("clean", "hex64", "home-path", "windows-path", "real-bearer", "wrong-key", "bad-enum"):
            yield f"enter snippet input shape {shape}", replace(state, mode="snippet", snippet_shape=shape)
        yield "enter two-click snippet component race", replace(state, mode="component")
        return
    if state.mode == "query":
        yield from frontend_query_steps(state, mutation)
        return
    if state.mode == "snippet":
        yield from frontend_snippet_steps(state, mutation)
        return
    yield from frontend_component_steps(state, mutation)


def account_transitions_remove_prior_account_cache_entries(state: FrontendState) -> bool:
    if state.mode != "query" or not state.query_event_done or state.query_event == "refresh-a":
        return True
    return not state.cache_a


def post_transition_reads_never_return_prior_account_data(state: FrontendState) -> bool:
    if state.mode != "query" or not state.query_read_done or state.auth_user == "A":
        return True
    return state.query_read_value != "A"


def same_account_session_refresh_preserves_the_query_cache(state: FrontendState) -> bool:
    if state.mode != "query" or state.query_event != "refresh-a" or not state.query_event_done:
        return True
    return state.cache_a


def token_shaped_hex_snippets_never_render_or_persist(state: FrontendState) -> bool:
    if state.mode != "snippet" or not state.snippet_has_hex:
        return True
    return not state.snippet_visible_or_stored


def local_path_snippets_never_render_or_persist(state: FrontendState) -> bool:
    if state.mode != "snippet" or not state.snippet_has_local_path:
        return True
    return not state.snippet_visible_or_stored


def non_placeholder_bearer_snippets_never_render_or_persist(state: FrontendState) -> bool:
    if state.mode != "snippet" or not state.snippet_has_real_bearer:
        return True
    return not state.snippet_visible_or_stored


def wrong_key_or_unknown_enum_snippets_never_render_or_persist(state: FrontendState) -> bool:
    if state.mode != "snippet" or not state.snippet_key_or_enum_invalid:
        return True
    return not state.snippet_visible_or_stored


def stale_snippet_responses_never_overwrite_current_state(state: FrontendState) -> bool:
    if state.mode != "component":
        return True
    return not state.stale_write


def unmounted_snippet_responses_never_write_component_state(state: FrontendState) -> bool:
    if state.mode != "component":
        return True
    return not state.unmounted_write


def fmt_frontend(state: FrontendState) -> str:
    if state.mode == "query":
        return (
            f"mode=query, event={state.query_event}, seeded={state.query_seeded}, eventDone={state.query_event_done}, "
            f"auth={state.auth_user}, cacheOwner={state.cache_owner}, cacheA={state.cache_a}, cacheB={state.cache_b}, read={state.query_read_value}, "
            f"inflight=(present={state.query_inflight_a},done={state.query_inflight_done},destroyed={state.query_inflight_destroyed})"
        )
    if state.mode == "snippet":
        return (
            f"mode=snippet, shape={state.snippet_shape}, parsed={state.snippet_parsed}, visible={state.snippet_visible_or_stored}, "
            f"hex={state.snippet_has_hex}, path={state.snippet_has_local_path}, bearer={state.snippet_has_real_bearer}, invalid={state.snippet_key_or_enum_invalid}"
        )
    if state.mode == "component":
        return (
            f"mode=component, mounted={state.component_mounted}, version={state.component_version}, "
            f"r1={state.request1_state}@v{state.request1_version}, r2={state.request2_state}@v{state.request2_version}, "
            f"panel={state.panel_state}, staleWrite={state.stale_write}, unmountedWrite={state.unmounted_write}"
        )
    return f"mode={state.mode}"


# ── Harness registration ───────────────────────────────────────────────────


def _helper_check(invariant: str, predicate, mutation: HelperMutation = "none"):
    return bfs_check(
        model=HELPER_MODEL if mutation == "none" else f"{HELPER_MODEL}/{mutation}",
        invariant=invariant,
        initial=(HELPER_INITIAL,),
        successors=lambda state: helper_steps(state, mutation),
        holds=predicate,
    )


def _hub_check(invariant: str, predicate, mutation: HubMutation = "none"):
    return bfs_check(
        model=HUB_MODEL if mutation == "none" else f"{HUB_MODEL}/{mutation}",
        invariant=invariant,
        initial=(HUB_INITIAL,),
        successors=lambda state: hub_steps(state, mutation),
        holds=predicate,
    )


def _frontend_check(invariant: str, predicate, mutation: FrontendMutation = "none"):
    return bfs_check(
        model=FRONTEND_MODEL if mutation == "none" else f"{FRONTEND_MODEL}/{mutation}",
        invariant=invariant,
        initial=(FRONTEND_INITIAL,),
        successors=lambda state: frontend_steps(state, mutation),
        holds=predicate,
    )


HELPER_SPECS = (
    ("concurrent HelperDevice/Room lock waits never form a deadlock cycle", helper_lock_waits_never_form_a_cycle),
    ("create/revoke lock acquisitions follow the canonical HelperDevice then Room order", helper_lock_acquisitions_follow_canonical_order),
    ("create_seat and revoke_helper never hold a Room row lock without first holding HelperDevice", create_and_revoke_never_hold_room_without_helper),
    ("every successful create_seat uses the locked freshly reread HelperDevice row", successful_create_uses_locked_fresh_helper_row),
    ("a create carrying pre-revocation authentication never commits after helper revocation", successful_create_never_commits_after_revocation),
    ("committed helper revocation leaves no live AgentSeat for that helper", committed_revocation_leaves_no_live_helper_seat),
    ("committed helper revocation leaves no orphaned RoomPermission for that helper's seats", committed_revocation_leaves_no_helper_room_permission),
)

HUB_SPECS = (
    ("redirects are never followed and never forward helper credentials cross-origin", redirects_never_forward_helper_credentials),
    ("every in-flight Hub request carries a composed timeout signal", inflight_hub_requests_always_have_a_timeout),
    ("declared over-1MiB responses are rejected before entering the streaming reader", declared_oversize_responses_never_enter_the_streaming_reader),
    ("retained Hub response bytes never exceed the 1 MiB cumulative cap", retained_hub_response_bytes_never_exceed_one_mib),
    ("an observed stream overflow is cancelled and never accepted as successful JSON", stream_overflow_is_cancelled_and_never_accepted),
    ("status-only Hub responses initiate cancellation of intentionally unread body streams", status_only_hub_response_bodies_are_closed),
    ("terminal streaming responses release the reader lock in every outcome", terminal_streaming_reader_locks_are_released),
    ("completed member shutdown clears expiry, history, and peer periodic timers", completed_member_shutdown_clears_every_periodic_timer),
    ("diagnostic output never contains mhp/mpc/mjt helper token shapes", diagnostics_never_emit_helper_token_shapes),
    ("diagnostic output never contains bare 64-character hex tokens", diagnostics_never_emit_bare_64_hex_tokens),
    ("diagnostic output never contains secret assignment values", diagnostics_never_emit_secret_assignment_values),
)

FRONTEND_SPECS = (
    ("logout, 401 invalidation, and account switching remove prior-account cache entries", account_transitions_remove_prior_account_cache_entries),
    ("post-transition cache reads never return prior-account data", post_transition_reads_never_return_prior_account_data),
    ("refreshing the same account session preserves that account's query cache", same_account_session_refresh_preserves_the_query_cache),
    ("snippets containing token-shaped 64-character hex never render or persist", token_shaped_hex_snippets_never_render_or_persist),
    ("snippets containing local user/home paths never render or persist", local_path_snippets_never_render_or_persist),
    ("snippets containing a non-placeholder Bearer token never render or persist", non_placeholder_bearer_snippets_never_render_or_persist),
    ("snippets with the wrong key or a non-whitelisted enum never render or persist", wrong_key_or_unknown_enum_snippets_never_render_or_persist),
    ("stale snippet responses never overwrite the current component state", stale_snippet_responses_never_overwrite_current_state),
    ("snippet responses arriving after unmount never write component state", unmounted_snippet_responses_never_write_component_state),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_helper_check(name, predicate), fmt_helper, "proved") for name, predicate in HELPER_SPECS]
        checks.extend((_hub_check(name, predicate), fmt_hub, "proved") for name, predicate in HUB_SPECS)
        checks.extend((_frontend_check(name, predicate), fmt_frontend, "proved") for name, predicate in FRONTEND_SPECS)
        return checks

    helper_variants = (
        (
            "create-reverses-room-helper-order",
            "mutation reversing create_seat to Room then HelperDevice creates a lock wait cycle",
            helper_lock_waits_never_form_a_cycle,
        ),
        (
            "create-skips-helper-lock",
            "mutation skipping the HelperDevice row lock lets an unscanned seat survive revocation",
            committed_revocation_leaves_no_live_helper_seat,
        ),
        (
            "create-skips-revoked-recheck",
            "mutation skipping the locked revoked_at recheck lets stale pre-revocation authentication commit",
            successful_create_never_commits_after_revocation,
        ),
        (
            "revoke-scan-outside-helper-lock",
            "mutation scanning outside helper-lock serialization misses a serialized create and leaves a live seat",
            committed_revocation_leaves_no_live_helper_seat,
        ),
        (
            "retire-leaves-permissions",
            "mutation retiring scanned seats without permission cleanup leaves orphaned RoomPermission rows",
            committed_revocation_leaves_no_helper_room_permission,
        ),
    )
    hub_variants = (
        (
            "redirect-passed-through",
            "mutation allowing redirects forwards helper credentials to a third-party endpoint",
            redirects_never_forward_helper_credentials,
        ),
        (
            "timeout-signal-missing",
            "mutation omitting AbortSignal.timeout leaves an in-flight Hub request without a deadline",
            inflight_hub_requests_always_have_a_timeout,
        ),
        (
            "oversize-response-buffered",
            "mutation buffering over-1MiB responses violates the cumulative memory bound",
            retained_hub_response_bytes_never_exceed_one_mib,
        ),
        (
            "status-body-left-open",
            "mutation leaving status-only response bodies open retains keep-alive resources",
            status_only_hub_response_bodies_are_closed,
        ),
        (
            "shutdown-skips-peer-timer",
            "mutation omitting clearInterval(deps.peerTimer) leaves peer refresh active after shutdown",
            completed_member_shutdown_clears_every_periodic_timer,
        ),
        (
            "diagnostic-helper-token-missing",
            "mutation omitting helper-token redaction emits an mhp/mpc/mjt token shape",
            diagnostics_never_emit_helper_token_shapes,
        ),
        (
            "diagnostic-hex-redaction-missing",
            "mutation omitting bare-hex redaction emits a 64-character secret token",
            diagnostics_never_emit_bare_64_hex_tokens,
        ),
        (
            "diagnostic-secret-assignment-missing",
            "mutation omitting assignment redaction emits a secret= value",
            diagnostics_never_emit_secret_assignment_values,
        ),
    )
    frontend_variants = (
        (
            "account-switch-skips-cache-clear",
            "mutation skipping appQueryClient.clear lets account B read account A cache data",
            post_transition_reads_never_return_prior_account_data,
        ),
        (
            "hex-redaction-missing",
            "mutation omitting the 64-character hex check renders or persists a secret-shaped snippet",
            token_shaped_hex_snippets_never_render_or_persist,
        ),
        (
            "path-redaction-missing",
            "mutation omitting the local path check renders or persists a user home path",
            local_path_snippets_never_render_or_persist,
        ),
        (
            "bearer-redaction-missing",
            "mutation omitting the Bearer check renders or persists a non-placeholder bearer token",
            non_placeholder_bearer_snippets_never_render_or_persist,
        ),
        (
            "wrong-key-or-enum-accepted",
            "mutation accepting wrong keys or unknown enums crosses the typed snippet boundary",
            wrong_key_or_unknown_enum_snippets_never_render_or_persist,
        ),
        (
            "stale-version-guard-missing",
            "mutation removing requestVersionRef lets an older response overwrite the latest state",
            stale_snippet_responses_never_overwrite_current_state,
        ),
    )

    checks = []
    for mutation, invariant, predicate in helper_variants:
        checks.append((_helper_check(invariant, predicate, mutation), fmt_helper, "counterexample"))
    for mutation, invariant, predicate in hub_variants:
        checks.append((_hub_check(invariant, predicate, mutation), fmt_hub, "counterexample"))
    for mutation, invariant, predicate in frontend_variants:
        checks.append((_frontend_check(invariant, predicate, mutation), fmt_frontend, "counterexample"))
    return checks
