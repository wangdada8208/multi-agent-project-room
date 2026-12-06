"""Model 28 — explicit revocation expiry, WS handshake cleanup, cache eviction floors, and room-scoped async state.

Grounding (real code, origin/main 631f7c6):

- ``_write_revoke_other_memory`` stores an explicit ``exp`` beside the memory
  revoke-before marker.  The value is the maximum of the cutoff plus the token
  TTL slack, any existing marker expiry, and every indexed session expiry.
  ``_prune_memory`` removes that marker only after the explicit expiry, while
  legacy or malformed entries without a finite expiry are retained and fail
  closed in ``session_claims_revoked``: ``backend/app/core/security.py``.
- ``handle_chat`` performs the WebSocket handshake in the order connect,
  authorization registration, presence snapshot, and join broadcast.  Every
  exception, cancellation, normal disconnect, and handshake failure passes
  through ``finally: connection_manager.disconnect(room_id, websocket)``:
  ``backend/app/chat/ws_handler.py`` and ``backend/app/ws/connection_manager.py``.
- ``GroupMemberCache`` keeps a monotone ``invalidationFloor`` when the bounded
  invalidation index evicts an older group marker.  ``epoch(groupId)`` is the
  maximum of the exact marker and that floor, and an in-flight refresh writes
  only when the epoch at completion still equals the epoch captured at start:
  ``workers/xmtp-member/src/senderPolicy.ts``.
- Room-scoped frontend async completions are fenced by room.  Composer send
  settlement checks the room key captured at submission, approval decisions
  store errors and approved requests with their room, seat updates scope busy
  and error state by room, ``clearRoomPlaintext`` clears attachment plaintext
  caches plus the reply target, and the chat store retains at most 2000
  messages per room: ``frontend/src/components/room/Composer.tsx``,
  ``frontend/src/hooks/room/useRoomRequestDecisions.ts``,
  ``frontend/src/hooks/room/useSeatWorkStates.ts``,
  ``frontend/src/hooks/room/useRoomWorkspace.ts``, and
  ``frontend/src/stores/chatStore.ts``.

Finite scope: three compact machines avoid a Cartesian product of unrelated
state.  The server machine is a disjoint union of two ownership domains: one
user's revoke-before memory lifecycle with normalized integer time 0..8, and
one WebSocket handshake.  It does not model Redis, exact per-session revocation
entries, or post-handshake message frames; those are covered by earlier models.
The worker machine uses two groups, one cache slot, one invalidation slot, one
in-flight refresh, and epochs zero through three.  Membership versions model
only whether the fetched list is stale, not network or cryptographic detail.
The frontend machine uses rooms A and B, one in-flight operation per kind,
symbolic plaintext ownership labels, and a single 2001-message burst to cross
the retention bound.  It models room-scoped state ownership, not React rendering.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ServerMutation = Literal[
    "none",
    "exp-not-max",
    "no-exp-entry-dropped",
    "expired-valid-entry-retained",
    "malformed-fails-open",
    "ws-finally-skipped",
]
CacheMutation = Literal[
    "none",
    "floor-dropped",
    "stale-refresh-writes",
    "skip-forced-refresh",
    "cache-eviction-disabled",
]
FrontendMutation = Literal[
    "none",
    "unscoped-send-settlement",
    "unscoped-approval-seat-settlement",
    "plaintext-clear-skips-caches",
    "retention-unbounded",
]

SERVER_MODEL = "revoke-before-explicit-expiry-and-ws-cleanup"
CACHE_MODEL = "eviction-floor-monotone-epoch"
FRONTEND_MODEL = "frontend-cross-room-async-isolation"


# ── Explicit revoke-before expiry and WebSocket handshake cleanup ──────────


AUTH_CUTOFF = 2
AUTH_BASE_EXP = 5
AUTH_EXISTING_EXP = 6
AUTH_INDEX_SESSION_EXP = 7
AUTH_REQUIRED_EXP = max(AUTH_BASE_EXP, AUTH_EXISTING_EXP, AUTH_INDEX_SESSION_EXP)
AUTH_MAX_NOW = 8


@dataclass(frozen=True)
class ServerState:
    mode: str  # start / auth / ws
    auth_scenario: str  # none / valid / legacy / malformed
    now: int
    auth_phase: str  # none / ready / revoked / index-empty
    index_present: bool
    entry_kind: str  # absent / valid / legacy / malformed
    entry_exp: int | None
    last_check: str  # none / revoked / allowed
    prune_after_expiry: bool
    ws_phase: str  # idle / register / presence / broadcast / loop / done / failed
    ws_connection: bool
    ws_participant: bool


SERVER_INITIAL = ServerState(
    mode="start",
    auth_scenario="none",
    now=0,
    auth_phase="none",
    index_present=False,
    entry_kind="absent",
    entry_exp=None,
    last_check="none",
    prune_after_expiry=False,
    ws_phase="idle",
    ws_connection=False,
    ws_participant=False,
)


def apply_memory_prune(state: ServerState, mutation: ServerMutation) -> ServerState:
    prune_after_expiry = state.prune_after_expiry
    entry_kind = state.entry_kind
    entry_exp = state.entry_exp
    if entry_kind == "valid" and entry_exp is not None and entry_exp <= state.now:
        prune_after_expiry = True
        if mutation != "expired-valid-entry-retained":
            entry_kind = "absent"
            entry_exp = None
    elif entry_kind in ("legacy", "malformed") and mutation == "no-exp-entry-dropped":
        entry_kind = "absent"
        entry_exp = None
    return replace(
        state,
        entry_kind=entry_kind,
        entry_exp=entry_exp,
        prune_after_expiry=prune_after_expiry,
    )


def memory_check_result(state: ServerState, mutation: ServerMutation) -> str:
    if state.entry_kind == "absent":
        return "allowed"
    if state.entry_kind == "malformed":
        return "allowed" if mutation == "malformed-fails-open" else "revoked"
    return "revoked"


def finish_ws_handshake(state: ServerState, outcome: str, mutation: ServerMutation) -> ServerState:
    cleanup = mutation != "ws-finally-skipped"
    return replace(
        state,
        ws_phase="done" if outcome == "normal" else "failed",
        ws_connection=state.ws_connection and not cleanup,
        ws_participant=state.ws_participant and not cleanup,
    )


def server_steps(state: ServerState, mutation: ServerMutation) -> Iterable[tuple[str, ServerState]]:
    if state.mode == "start":
        yield "memory fallback loads the normal revoke-other-sessions lifecycle", replace(
            state,
            mode="auth",
            auth_scenario="valid",
            auth_phase="ready",
            index_present=True,
        )
        yield "memory fallback loads a legacy revoke-before entry without an explicit expiry", replace(
            state,
            mode="auth",
            auth_scenario="legacy",
            auth_phase="revoked",
            entry_kind="legacy",
        )
        yield "memory fallback loads a malformed revoke-before entry without a finite expiry", replace(
            state,
            mode="auth",
            auth_scenario="malformed",
            auth_phase="revoked",
            entry_kind="malformed",
        )
        yield "a WebSocket client begins the room handshake", replace(state, mode="ws")
        return

    if state.mode == "auth":
        if state.now < AUTH_MAX_NOW:
            yield "time advances by one normalized step without an implicit prune", replace(
                state,
                now=state.now + 1,
            )

        if state.entry_kind != "absent":
            yield "_prune_memory runs at the current time", apply_memory_prune(state, mutation)

        if state.auth_scenario == "valid":
            if state.auth_phase == "ready":
                written_exp = AUTH_REQUIRED_EXP
                if mutation == "exp-not-max":
                    written_exp = AUTH_BASE_EXP
                yield "revoke_other_sessions writes cutoff, keep_sid, and explicit exp=max(ttl slack, existing, session exp)", replace(
                    state,
                    auth_phase="revoked",
                    entry_kind="valid",
                    entry_exp=written_exp,
                )
            if state.auth_phase == "revoked" and state.index_present and state.entry_exp is not None and state.now < state.entry_exp:
                yield "the session index becomes empty before the explicit revoke-before expiry", replace(
                    state,
                    auth_phase="index-empty",
                    index_present=False,
                )
            if state.auth_phase in ("revoked", "index-empty"):
                pruned = apply_memory_prune(state, mutation)
                yield "session_claims_revoked prunes first, then evaluates an old non-keep JWT", replace(
                    pruned,
                    last_check=memory_check_result(pruned, mutation),
                )
        elif state.auth_phase == "revoked":
            pruned = apply_memory_prune(state, mutation)
            yield "session_claims_revoked evaluates a legacy or malformed revoke-before entry", replace(
                pruned,
                last_check=memory_check_result(pruned, mutation),
            )
        return

    if state.mode == "ws":
        if state.ws_phase == "idle":
            yield "connect accepts the socket and adds it to the room connection registry", replace(
                state,
                ws_phase="register",
                ws_connection=True,
            )
            yield "connect raises or is cancelled before registration and still reaches finally", finish_ws_handshake(
                state,
                "failed",
                mutation,
            )
            return
        if state.ws_phase == "register":
            yield "register attaches the authenticated participant metadata", replace(
                state,
                ws_phase="presence",
                ws_participant=True,
            )
            yield "register raises or is cancelled after connect and still reaches finally", finish_ws_handshake(
                state,
                "failed",
                mutation,
            )
            return
        if state.ws_phase == "presence":
            yield "the initial presence snapshot is sent", replace(state, ws_phase="broadcast")
            yield "presence snapshot sending raises or is cancelled and still reaches finally", finish_ws_handshake(
                state,
                "failed",
                mutation,
            )
            return
        if state.ws_phase == "broadcast":
            yield "the join broadcast completes and the socket enters the receive loop", replace(state, ws_phase="loop")
            yield "the join broadcast raises or is cancelled and still reaches finally", finish_ws_handshake(
                state,
                "failed",
                mutation,
            )
            return
        if state.ws_phase == "loop":
            yield "the client disconnects normally and finally disconnects the registration", finish_ws_handshake(
                state,
                "normal",
                mutation,
            )
            yield "the receive loop raises or is cancelled and finally disconnects the registration", finish_ws_handshake(
                state,
                "failed",
                mutation,
            )


def revoke_exp_is_the_explicit_maximum(state: ServerState) -> bool:
    if state.auth_scenario != "valid" or state.entry_kind != "valid":
        return True
    return state.entry_exp == AUTH_REQUIRED_EXP


def old_non_keep_tokens_stay_revoked_before_explicit_expiry(state: ServerState) -> bool:
    if state.auth_scenario != "valid" or state.auth_phase not in ("revoked", "index-empty"):
        return True
    if state.now >= AUTH_REQUIRED_EXP:
        return True
    return state.last_check != "allowed"


def expired_valid_entries_are_reclaimed_by_prune(state: ServerState) -> bool:
    return not (state.prune_after_expiry and state.entry_kind == "valid")


def entries_without_expiry_fail_closed_and_are_not_dropped(state: ServerState) -> bool:
    if state.auth_scenario not in ("legacy", "malformed"):
        return True
    if state.entry_kind == "absent":
        return False
    return state.last_check != "allowed"


def terminal_ws_states_have_no_connection_registry_residue(state: ServerState) -> bool:
    if state.ws_phase not in ("done", "failed"):
        return True
    return not state.ws_connection and not state.ws_participant


def fmt_server(state: ServerState) -> str:
    return (
        f"mode={state.mode}, scenario={state.auth_scenario}, now={state.now}, phase={state.auth_phase}, "
        f"index={state.index_present}, entry={state.entry_kind}, exp={state.entry_exp}, "
        f"check={state.last_check}, pruneAfterExpiry={state.prune_after_expiry}, "
        f"ws={state.ws_phase}, conn={state.ws_connection}, participant={state.ws_participant}"
    )


def _server_check(invariant: str, predicate, mutation: ServerMutation = "none"):
    return bfs_check(
        model=SERVER_MODEL if mutation == "none" else f"{SERVER_MODEL}/{mutation}",
        invariant=invariant,
        initial=(SERVER_INITIAL,),
        successors=lambda state: server_steps(state, mutation),
        holds=predicate,
    )


# ── Group member invalidation floor across bounded eviction ────────────────


CACHE_GROUPS = ("g1", "g2")
CACHE_MAX_ENTRIES = 1
INVALIDATION_MAX_ENTRIES = 1
CACHE_EPOCH_CAP = 3


@dataclass(frozen=True)
class EpochCacheState:
    invalidations: tuple[tuple[str, int], ...]
    floor: int
    max_evicted_epoch: int
    next_epoch: int
    high_g1: int
    high_g2: int
    version_g1: int
    version_g2: int
    cache: tuple[tuple[str, int], ...]  # insertion-ordered (group, membership version)
    inflight_group: str
    inflight_gen: int
    inflight_version: int
    inflight_auth: bool
    auth_epoch_before: int
    force_refresh_bypassed: bool
    epoch_bypass_allow: bool


CACHE_INITIAL = EpochCacheState(
    invalidations=(),
    floor=0,
    max_evicted_epoch=0,
    next_epoch=0,
    high_g1=0,
    high_g2=0,
    version_g1=0,
    version_g2=0,
    cache=(("g1", 0),),
    inflight_group="",
    inflight_gen=0,
    inflight_version=0,
    inflight_auth=False,
    auth_epoch_before=-1,
    force_refresh_bypassed=False,
    epoch_bypass_allow=False,
)


def cache_epoch(state: EpochCacheState, group: str) -> int:
    exact = 0
    for name, epoch in state.invalidations:
        if name == group:
            exact = epoch
    return max(exact, state.floor)


def cache_version(state: EpochCacheState, group: str) -> int:
    return state.version_g1 if group == "g1" else state.version_g2


def without_cache_group(cache: tuple[tuple[str, int], ...], group: str):
    return tuple(item for item in cache if item[0] != group)


def invalidate_group(state: EpochCacheState, group: str, mutation: CacheMutation) -> EpochCacheState:
    new_epoch = state.next_epoch + 1
    invalidations = [(name, epoch) for name, epoch in state.invalidations if name != group]
    invalidations.append((group, new_epoch))
    floor = state.floor
    max_evicted = state.max_evicted_epoch
    while len(invalidations) > INVALIDATION_MAX_ENTRIES:
        evicted_group, evicted_epoch = invalidations.pop(0)
        max_evicted = max(max_evicted, evicted_epoch)
        if mutation != "floor-dropped":
            floor = max(floor, evicted_epoch)
    cache = without_cache_group(state.cache, group)
    return replace(
        state,
        invalidations=tuple(invalidations),
        floor=floor,
        max_evicted_epoch=max_evicted,
        next_epoch=new_epoch,
        high_g1=max(state.high_g1, new_epoch if group == "g1" else 0),
        high_g2=max(state.high_g2, new_epoch if group == "g2" else 0),
        version_g1=state.version_g1 + (1 if group == "g1" else 0),
        version_g2=state.version_g2 + (1 if group == "g2" else 0),
        cache=cache,
    )


def write_cache_entry(
    state: EpochCacheState,
    group: str,
    version: int,
    mutation: CacheMutation,
) -> tuple[tuple[str, int], ...]:
    cache = list(without_cache_group(state.cache, group))
    cache.append((group, version))
    if mutation != "cache-eviction-disabled":
        while len(cache) > CACHE_MAX_ENTRIES:
            cache.pop(0)
    return tuple(cache)


def cache_steps(state: EpochCacheState, mutation: CacheMutation) -> Iterable[tuple[str, EpochCacheState]]:
    if not state.force_refresh_bypassed and state.inflight_group == "" and state.auth_epoch_before < 0:
        if mutation == "skip-forced-refresh":
            yield "mutation: a revoked sender is authorized from the warm cache without forceRefresh", replace(
                state,
                force_refresh_bypassed=True,
            )
        else:
            epoch = cache_epoch(state, "g1")
            yield "revoked sender authorization captures the epoch and starts a forced member refresh", replace(
                state,
                inflight_group="g1",
                inflight_gen=epoch,
                inflight_version=state.version_g1,
                inflight_auth=True,
                auth_epoch_before=epoch,
            )

    if state.inflight_group == "":
        for group in CACHE_GROUPS:
            epoch = cache_epoch(state, group)
            yield f"an ordinary member refresh starts for {group} at epoch {epoch}", replace(
                state,
                inflight_group=group,
                inflight_gen=epoch,
                inflight_version=cache_version(state, group),
                inflight_auth=False,
            )

    for group in CACHE_GROUPS:
        if state.next_epoch < CACHE_EPOCH_CAP:
            yield f"invalidate {group}, evict the oldest invalidation marker, and delete that group's cache entry", invalidate_group(
                state,
                group,
                mutation,
            )

    if state.inflight_group:
        group = state.inflight_group
        current_epoch = cache_epoch(state, group)
        should_write = current_epoch == state.inflight_gen or mutation == "stale-refresh-writes"
        cache = state.cache
        if should_write:
            cache = write_cache_entry(state, group, state.inflight_version, mutation)
        epoch_bypass_allow = state.epoch_bypass_allow
        if (
            state.inflight_auth
            and current_epoch == state.auth_epoch_before
            and state.inflight_version != cache_version(state, group)
        ):
            epoch_bypass_allow = True
        yield f"the in-flight member refresh for {group} completes and applies the epoch write fence", replace(
            state,
            cache=cache,
            inflight_group="",
            inflight_gen=0,
            inflight_version=0,
            inflight_auth=False,
            auth_epoch_before=-1,
            epoch_bypass_allow=epoch_bypass_allow,
        )


def eviction_floor_preserves_cross_epoch_lower_bounds(state: EpochCacheState) -> bool:
    return (
        state.floor >= state.max_evicted_epoch
        and cache_epoch(state, "g1") >= state.high_g1
        and cache_epoch(state, "g2") >= state.high_g2
    )


def stale_inflight_member_lists_never_reenter_cache(state: EpochCacheState) -> bool:
    for group, version in state.cache:
        if version != cache_version(state, group):
            return False
    return True


def revoked_authorization_never_bypasses_force_refresh_or_epoch_change(state: EpochCacheState) -> bool:
    return not state.force_refresh_bypassed and not state.epoch_bypass_allow


def member_cache_and_invalidation_index_stay_bounded(state: EpochCacheState) -> bool:
    return len(state.cache) <= CACHE_MAX_ENTRIES and len(state.invalidations) <= INVALIDATION_MAX_ENTRIES


def fmt_cache(state: EpochCacheState) -> str:
    return (
        f"invalidations={list(state.invalidations)}, floor={state.floor}, maxEvicted={state.max_evicted_epoch}, "
        f"next={state.next_epoch}, high=({state.high_g1},{state.high_g2}), versions=({state.version_g1},{state.version_g2}), "
        f"cache={list(state.cache)}, inflight=({state.inflight_group},gen={state.inflight_gen},version={state.inflight_version}), "
        f"authBefore={state.auth_epoch_before}, forceBypass={state.force_refresh_bypassed}, epochBypass={state.epoch_bypass_allow}"
    )


def _cache_check(invariant: str, predicate, mutation: CacheMutation = "none"):
    return bfs_check(
        model=CACHE_MODEL if mutation == "none" else f"{CACHE_MODEL}/{mutation}",
        invariant=invariant,
        initial=(CACHE_INITIAL,),
        successors=lambda state: cache_steps(state, mutation),
        holds=predicate,
    )


# ── Frontend cross-room async isolation, plaintext cleanup, and retention ──


ROOMS = ("A", "B")
RETENTION_LIMIT = 2000
RETENTION_BURST = 2001


@dataclass(frozen=True)
class FrontendState:
    mode: str  # start / async / plaintext / retention
    active: str
    draft: tuple[bool, bool]
    send_inflight: tuple[bool, bool]
    error: tuple[bool, bool]
    syncing: tuple[bool, bool]
    pending_send: tuple[bool, bool]
    pending_decision: str
    pending_seat: str
    attachment_plaintext: bool
    xmtp_plaintext: bool
    reply_room: str
    clear_ran: bool
    foreign_send_effect: bool
    foreign_scoped_effect: bool
    messages_a: int
    messages_b: int


FRONTEND_INITIAL = FrontendState(
    mode="start",
    active="A",
    draft=(False, False),
    send_inflight=(False, False),
    error=(False, False),
    syncing=(False, False),
    pending_send=(False, False),
    pending_decision="",
    pending_seat="",
    attachment_plaintext=False,
    xmtp_plaintext=False,
    reply_room="",
    clear_ran=False,
    foreign_send_effect=False,
    foreign_scoped_effect=False,
    messages_a=0,
    messages_b=0,
)


def room_index(room: str) -> int:
    return 0 if room == "A" else 1


def other_room(room: str) -> str:
    return "B" if room == "A" else "A"


def tuple_set(values: tuple[bool, bool], room: str, value: bool) -> tuple[bool, bool]:
    index = room_index(room)
    return (value, values[1]) if index == 0 else (values[0], value)


def frontend_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    active = state.active
    active_index = room_index(active)

    if state.mode == "start":
        yield "model room-scoped asynchronous send, approval, and seat operations", replace(state, mode="async")
        yield "model plaintext cleanup at lock or room teardown", replace(state, mode="plaintext")
        yield "model bounded per-room chat-store retention", replace(state, mode="retention")
        return

    if state.mode == "async" and not state.draft[active_index]:
        yield f"type a draft in room {active}", replace(
            state,
            draft=tuple_set(state.draft, active, True),
        )

    if state.mode == "async" and not state.send_inflight[active_index]:
        yield f"start an async send in room {active}", replace(
            state,
            send_inflight=tuple_set(state.send_inflight, active, True),
            pending_send=tuple_set(state.pending_send, active, True),
        )

    if state.mode == "async" and state.pending_decision == "":
        yield f"start an approval decision in room {active}", replace(state, pending_decision=active)
    if state.mode == "async" and state.pending_seat == "":
        yield f"start a seat work-state update in room {active}", replace(state, pending_seat=active)

    yield f"switch from room {active} to room {other_room(active)}", replace(state, active=other_room(active))

    if state.mode == "plaintext" and not state.attachment_plaintext:
        yield f"prepare encrypted attachment plaintext and a reply target in room {active}", replace(
            state,
            attachment_plaintext=True,
            xmtp_plaintext=True,
            reply_room=active,
            clear_ran=False,
        )

    if state.mode == "plaintext" and (state.attachment_plaintext or state.xmtp_plaintext or state.reply_room):
        if mutation == "plaintext-clear-skips-caches":
            yield "mutation: clearRoomPlaintext leaves attachment plaintext and the reply target behind", replace(
                state,
                xmtp_plaintext=False,
                clear_ran=True,
            )
        else:
            yield "lock or room teardown runs clearRoomPlaintext synchronously", replace(
                state,
                attachment_plaintext=False,
                xmtp_plaintext=False,
                reply_room="",
                clear_ran=True,
            )

    for room in ROOMS if state.mode == "async" else ():
        index = room_index(room)
        if state.pending_send[index]:
            for result in ("sent", "failed"):
                foreign = room != active
                unscoped = foreign and mutation == "unscoped-send-settlement"
                draft = state.draft
                send_inflight = state.send_inflight
                error = state.error
                foreign_effect = state.foreign_send_effect
                if unscoped:
                    draft = tuple_set(draft, active, False)
                    send_inflight = tuple_set(send_inflight, active, False)
                    error = tuple_set(error, active, True)
                    foreign_effect = True
                elif not foreign:
                    send_inflight = tuple_set(send_inflight, room, False)
                    if result == "sent":
                        draft = tuple_set(draft, room, False)
                    else:
                        error = tuple_set(error, room, True)
                label = f"{result} send result for room {room} settles"
                if foreign:
                    label += " after the user switched away"
                if unscoped:
                    label = f"mutation: unscoped {result} send result for room {room} mutates active room {active}"
                yield label, replace(
                    state,
                    draft=draft,
                    send_inflight=send_inflight,
                    error=error,
                    pending_send=tuple_set(state.pending_send, room, False),
                    foreign_send_effect=foreign_effect,
                )

    for kind, pending in (("approval decision", state.pending_decision), ("seat update", state.pending_seat)) if state.mode == "async" else ():
        if pending:
            for result in ("ok", "failed"):
                foreign = pending != active
                unscoped = foreign and mutation == "unscoped-approval-seat-settlement"
                error = state.error
                syncing = state.syncing
                foreign_effect = state.foreign_scoped_effect
                if unscoped:
                    error = tuple_set(error, active, True)
                    syncing = tuple_set(syncing, active, result == "ok")
                    foreign_effect = True
                elif result == "failed":
                    error = tuple_set(error, pending, True)
                else:
                    syncing = tuple_set(syncing, pending, True)
                label = f"{kind} started in room {pending} finishes {result}"
                if unscoped:
                    label = f"mutation: unscoped {kind} from room {pending} publishes state into active room {active}"
                yield label, replace(
                    state,
                    error=error,
                    syncing=syncing,
                    pending_decision="" if kind == "approval decision" else state.pending_decision,
                    pending_seat="" if kind == "seat update" else state.pending_seat,
                    foreign_scoped_effect=foreign_effect,
                )

    if state.mode == "retention" and (active == "A" and state.messages_a < RETENTION_LIMIT or active == "B" and state.messages_b < RETENTION_LIMIT):
        current = state.messages_a if active == "A" else state.messages_b
        if mutation == "retention-unbounded":
            retained = current + RETENTION_BURST
            label = f"mutation: merge a {RETENTION_BURST}-message burst into room {active} without the per-room retention bound"
        else:
            retained = min(RETENTION_LIMIT, current + RETENTION_BURST)
            label = f"merge a {RETENTION_BURST}-message burst into room {active} and retain only the newest {RETENTION_LIMIT}"
        yield label, replace(
            state,
            messages_a=retained if active == "A" else state.messages_a,
            messages_b=retained if active == "B" else state.messages_b,
        )


def late_send_never_mutates_the_active_foreign_room(state: FrontendState) -> bool:
    return not state.foreign_send_effect


def approval_and_seat_results_never_cross_into_another_room(state: FrontendState) -> bool:
    return not state.foreign_scoped_effect


def plaintext_cleanup_leaves_no_attachment_cache_or_reply_target(state: FrontendState) -> bool:
    if not state.clear_ran:
        return True
    return not state.attachment_plaintext and not state.xmtp_plaintext and state.reply_room == ""


def chat_store_never_exceeds_per_room_retention_bound(state: FrontendState) -> bool:
    return state.messages_a <= RETENTION_LIMIT and state.messages_b <= RETENTION_LIMIT


def fmt_frontend(state: FrontendState) -> str:
    return (
        f"active={state.active}, draft={state.draft}, sendInFlight={state.send_inflight}, error={state.error}, "
        f"syncing={state.syncing}, pendingSend={state.pending_send}, decision={state.pending_decision}, "
        f"seat={state.pending_seat}, attachment={state.attachment_plaintext}, xmtp={state.xmtp_plaintext}, "
        f"reply={state.reply_room}, clearRan={state.clear_ran}, foreignSend={state.foreign_send_effect}, "
        f"foreignScoped={state.foreign_scoped_effect}, messages=({state.messages_a},{state.messages_b})"
    )


def _frontend_check(invariant: str, predicate, mutation: FrontendMutation = "none"):
    return bfs_check(
        model=FRONTEND_MODEL if mutation == "none" else f"{FRONTEND_MODEL}/{mutation}",
        invariant=invariant,
        initial=(FRONTEND_INITIAL,),
        successors=lambda state: frontend_steps(state, mutation),
        holds=predicate,
    )


# ── Harness registration ───────────────────────────────────────────────────


SERVER_SPECS = (
    ("a revoke-before memory entry stores exp as max(token TTL slack, existing expiry, indexed session expiry)", revoke_exp_is_the_explicit_maximum),
    ("an old non-keep JWT stays revoked after the session index empties until the explicit expiry", old_non_keep_tokens_stay_revoked_before_explicit_expiry),
    ("_prune_memory reclaims a valid revoke-before entry after its explicit expiry", expired_valid_entries_are_reclaimed_by_prune),
    ("legacy or malformed entries without exp fail closed and are never dropped early", entries_without_expiry_fail_closed_and_are_not_dropped),
    ("every terminal WebSocket handshake state has no connection or participant registry residue", terminal_ws_states_have_no_connection_registry_residue),
)

CACHE_SPECS = (
    ("invalidationFloor preserves every evicted epoch as a cross-group monotone lower bound", eviction_floor_preserves_cross_epoch_lower_bounds),
    ("a stale in-flight member list never writes back after invalidation and eviction", stale_inflight_member_lists_never_reenter_cache),
    ("a revoked sender never bypasses forceRefresh or the epoch-change authorization fence", revoked_authorization_never_bypasses_force_refresh_or_epoch_change),
    ("the member cache and invalidation index stay within their configured bounds", member_cache_and_invalidation_index_stay_bounded),
)

FRONTEND_SPECS = (
    ("a late send result from another room never clears the active room draft, send gate, or error state", late_send_never_mutates_the_active_foreign_room),
    ("approval and seat-work-state results never publish errors or syncing state into another room", approval_and_seat_results_never_cross_into_another_room),
    ("clearRoomPlaintext leaves no attachment plaintext cache, XMTP plaintext, or reply target", plaintext_cleanup_leaves_no_attachment_cache_or_reply_target),
    ("chatStore never retains more than 2000 messages in any one room", chat_store_never_exceeds_per_room_retention_bound),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_server_check(name, predicate), fmt_server, "proved")
            for name, predicate in SERVER_SPECS
        ]
        checks.extend(
            (_cache_check(name, predicate), fmt_cache, "proved")
            for name, predicate in CACHE_SPECS
        )
        checks.extend(
            (_frontend_check(name, predicate), fmt_frontend, "proved")
            for name, predicate in FRONTEND_SPECS
        )
        return checks

    server_variants = (
        (
            "exp-not-max",
            "mutation writing a revoke-before expiry below the explicit maximum revives an old token early",
            old_non_keep_tokens_stay_revoked_before_explicit_expiry,
        ),
        (
            "no-exp-entry-dropped",
            "mutation dropping a no-exp legacy or malformed entry makes a revoked old token fail open",
            entries_without_expiry_fail_closed_and_are_not_dropped,
        ),
        (
            "expired-valid-entry-retained",
            "mutation retaining an expired valid revoke-before entry defeats bounded memory reclamation",
            expired_valid_entries_are_reclaimed_by_prune,
        ),
        (
            "malformed-fails-open",
            "mutation treating a malformed revoke-before entry as unrevoked fails open",
            entries_without_expiry_fail_closed_and_are_not_dropped,
        ),
        (
            "ws-finally-skipped",
            "mutation skipping the finally disconnect leaves a zombie connection registration",
            terminal_ws_states_have_no_connection_registry_residue,
        ),
    )
    cache_variants = (
        (
            "floor-dropped",
            "mutation dropping invalidationFloor during eviction lets a group epoch fall back toward zero",
            eviction_floor_preserves_cross_epoch_lower_bounds,
        ),
        (
            "stale-refresh-writes",
            "mutation writing an in-flight refresh after an epoch change resurrects a stale member list",
            stale_inflight_member_lists_never_reenter_cache,
        ),
        (
            "skip-forced-refresh",
            "mutation trusting cache for a revoked sender bypasses the forced membership refresh",
            revoked_authorization_never_bypasses_force_refresh_or_epoch_change,
        ),
        (
            "cache-eviction-disabled",
            "mutation disabling cold-group eviction grows the member cache beyond its bound",
            member_cache_and_invalidation_index_stay_bounded,
        ),
    )
    frontend_variants = (
        (
            "unscoped-send-settlement",
            "mutation settling a foreign send without the room-key fence mutates the active room",
            late_send_never_mutates_the_active_foreign_room,
        ),
        (
            "unscoped-approval-seat-settlement",
            "mutation publishing approval or seat state without its room scope crosses into the active room",
            approval_and_seat_results_never_cross_into_another_room,
        ),
        (
            "plaintext-clear-skips-caches",
            "mutation skipping attachment and reply cleanup leaves plaintext residue after clearRoomPlaintext",
            plaintext_cleanup_leaves_no_attachment_cache_or_reply_target,
        ),
        (
            "retention-unbounded",
            "mutation removing the per-room retention filter keeps more than 2000 messages",
            chat_store_never_exceeds_per_room_retention_bound,
        ),
    )

    checks = []
    for mutation, invariant, predicate in server_variants:
        checks.append((_server_check(invariant, predicate, mutation), fmt_server, "counterexample"))
    for mutation, invariant, predicate in cache_variants:
        checks.append((_cache_check(invariant, predicate, mutation), fmt_cache, "counterexample"))
    for mutation, invariant, predicate in frontend_variants:
        checks.append((_frontend_check(invariant, predicate, mutation), fmt_frontend, "counterexample"))
    return checks
