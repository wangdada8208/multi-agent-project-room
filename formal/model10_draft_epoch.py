"""Model 10 — waiting-draft handoff and session/room epoch isolation.

Grounding (current real code):
- The first waiting-period draft is still exposed to the unchanged unlock
  component through module-local plaintext in ``waitingFirstDraft``.
  ``lockXmtpIdentity`` clears that projection together with key material:
  frontend/src/lib/xmtpUnlockSession.ts:56-94.
- ``waitingDraftRoomSlots`` now owns the room-scoped state machine.  Exactly
  one room owns the visible module projection; inactive room drafts live only
  in that room's in-memory slot, room activation moves rather than copies the
  draft, logout clears every slot, and rollback snapshots/restores the active
  projection around the lock boundary:
  frontend/src/hooks/room/waitingDraftRoomSlots.ts:1-73.
- Interactive handoff rollback calls the snapshot/restore pair around
  ``lockXmtpIdentity``; the explicit room lock destroys all waiting slots:
  frontend/src/hooks/room/useXmtpSession.ts:146-276.
- A successful handoff reads the module draft for the current room, resolves
  the room from the current location at persist time, writes through the
  encrypted draft store, then clears the module and component copies:
  frontend/src/components/XmtpUnlock.tsx:121-148 and 242-248.
- Composer consumes any same-room waiting projection that remains when it
  mounts, restores it into the visible input, and its debounced autosave writes
  only the existing encrypted draft representation:
  frontend/src/components/room/Composer.tsx:202-257.
- Draft records are keyed by ``roomId`` plus lowercase identity and encrypted
  before storage; per-key write versions prevent same-key write reordering:
  frontend/src/lib/encryptedDrafts.ts:38-59 and 74-126.
- XMTP message loading uses an effect-local active flag plus a generation
  counter, and clear/lock increments the generation before erasing visible
  state: frontend/src/hooks/room/useXmtpMessages.ts:40-68 and 80-208.
- Room routes are remounted per user+room key: frontend/src/App.tsx:118-160.

Finite scope: two rooms, one waiting draft, one unlock generation at a time,
one cancellation/relock path, one room switch, and one message/draft async
callback per epoch.  Draft content is represented by ownership labels; the
encrypted store is modeled as either absent, ciphertext, or incorrectly stored
plaintext.  This is enough to exercise loss, cross-room pollution and stale
epoch callbacks without unbounded strings or browser timing detail.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

# ---------------------------------------------------------------------------
# Waiting-draft lifecycle
# ---------------------------------------------------------------------------

StoreValue = str  # "absent", "cipher", or "plain"


@dataclass(frozen=True)
class DraftState:
    current_room: str
    origin_room: str | None
    module_draft: bool
    component_draft: bool
    attempt: str  # idle / working / ready / cancelled / done
    slot_a: bool
    slot_b: bool
    store_a: StoreValue
    store_b: StoreValue
    had_draft: bool
    lost: bool
    cross_room: bool
    plaintext_store: bool


DRAFT_INITIAL = DraftState(
    current_room="room-a",
    origin_room=None,
    module_draft=False,
    component_draft=False,
    attempt="idle",
    slot_a=False,
    slot_b=False,
    store_a="absent",
    store_b="absent",
    had_draft=False,
    lost=False,
    cross_room=False,
    plaintext_store=False,
)


def draft_derived(state: DraftState, **changes) -> DraftState:
    nxt = replace(state, **changes)
    saved = (
        nxt.store_a != "absent"
        or nxt.store_b != "absent"
        or nxt.slot_a
        or nxt.slot_b
    )
    lost = nxt.lost or (nxt.had_draft and not saved and not nxt.module_draft and not nxt.component_draft)
    plaintext = nxt.plaintext_store or nxt.store_a == "plain" or nxt.store_b == "plain"
    return replace(nxt, lost=lost, plaintext_store=plaintext)


def room_slot_fields(room: str) -> tuple[str, str]:
    return ("slot_a", "slot_b") if room == "room-a" else ("slot_b", "slot_a")


def activate_other_room_draft_scope(state: DraftState, other: str) -> DraftState:
    current_slot, other_slot = room_slot_fields(state.current_room)
    current_visible = state.module_draft or state.component_draft
    target_visible = state.slot_b if other == "room-b" else state.slot_a
    return draft_derived(
        state,
        current_room=other,
        module_draft=target_visible,
        component_draft=target_visible,
        **{
            current_slot: getattr(state, current_slot) or current_visible,
            other_slot: False,
        },
    )


def draft_successors(state: DraftState, *, mutate: bool = False) -> Iterable[tuple[str, DraftState]]:
    if not state.had_draft:
        yield "user types the first waiting-period draft in room-a", draft_derived(
            state,
            origin_room=state.current_room,
            module_draft=True,
            component_draft=True,
            had_draft=True,
        )

    if state.had_draft and state.component_draft and not state.module_draft:
        yield "user edits the visible waiting draft again", draft_derived(
            state,
            module_draft=True,
            component_draft=True,
        )

    if state.attempt in ("idle", "cancelled"):
        yield "user starts a new unlock handoff", draft_derived(state, attempt="working")

    if state.attempt == "working":
        yield "unlock session reaches the ready stage", draft_derived(state, attempt="ready")
        rollback_module = False if mutate else state.module_draft
        yield "user cancels the active unlock handoff", draft_derived(
            state,
            attempt="cancelled",
            module_draft=rollback_module,
        )
        yield "interactive handoff failure rolls back through the lock boundary", draft_derived(
            state,
            attempt="cancelled",
            module_draft=rollback_module,
        )
        yield "relock during handoff rolls back through the same lock boundary", draft_derived(
            state,
            attempt="cancelled",
            module_draft=rollback_module,
        )
        other = "room-b" if state.current_room == "room-a" else "room-a"
        if mutate:
            yield "mutation: room switch leaves the stale handoff and global draft alive", draft_derived(
                state,
                current_room=other,
            )
        else:
            yield "route unmount cancels the handoff and activates the other room draft scope", draft_derived(
                activate_other_room_draft_scope(state, other),
                attempt="cancelled",
            )

    if state.attempt in ("idle", "cancelled", "done") and not mutate:
        other = "room-b" if state.current_room == "room-a" else "room-a"
        yield "route switch activates the other room draft scope", activate_other_room_draft_scope(state, other)

    if mutate and state.attempt in ("working", "ready") and state.had_draft:
        yield "mutation: successful handoff drops the waiting draft instead of saving it", draft_derived(
            state,
            module_draft=False,
            component_draft=False,
        )

    if state.attempt == "ready":
        if state.module_draft:
            store_key = "store_a" if state.current_room == "room-a" else "store_b"
            value = "plain" if mutate else "cipher"
            cross = state.cross_room or (state.origin_room is not None and state.current_room != state.origin_room)
            yield "handoff persists the waiting draft into the current room's encrypted draft store", draft_derived(
                state,
                **{
                    store_key: value,
                    "module_draft": False,
                    "component_draft": False,
                    "attempt": "done",
                    "cross_room": cross,
                },
            )
        else:
            yield "handoff finds no module draft and therefore has nothing left to persist", draft_derived(
                state,
                attempt="done",
            )
    elif state.attempt == "done" and state.component_draft:
        yield "successful unlock unmounts the waiting draft textarea", draft_derived(
            state,
            component_draft=False,
        )


def waiting_draft_is_not_silently_lost(state: DraftState) -> bool:
    return not state.lost


def waiting_draft_never_crosses_rooms(state: DraftState) -> bool:
    return not state.cross_room


def waiting_draft_is_never_stored_as_plaintext(state: DraftState) -> bool:
    return not state.plaintext_store


def fmt_draft(state: DraftState) -> str:
    return (
        f"currentRoom={state.current_room}, originRoom={state.origin_room}, moduleDraft={state.module_draft}, "
        f"componentDraft={state.component_draft}, attempt={state.attempt}, slotA={state.slot_a}, slotB={state.slot_b}, "
        f"storeA={state.store_a}, storeB={state.store_b}, lost={state.lost}, "
        f"crossRoom={state.cross_room}, plaintextStore={state.plaintext_store}"
    )


# ---------------------------------------------------------------------------
# Room/session epoch isolation for asynchronous callbacks
# ---------------------------------------------------------------------------

Callback = tuple[str, int, str]  # kind, epoch, originating room


@dataclass(frozen=True)
class EpochState:
    current_room: str
    epoch: int
    pending: tuple[Callback, ...]
    history_owner: str | None
    composer_owner: str | None


EPOCH_INITIAL = EpochState(
    current_room="room-a",
    epoch=0,
    pending=(),
    history_owner=None,
    composer_owner=None,
)


def epoch_successors(state: EpochState, *, mutate: bool = False) -> Iterable[tuple[str, EpochState]]:
    # Start at most one message-sync callback and one encrypted-draft load in
    # the current epoch.  A room remount or lock creates a new epoch and can
    # therefore start fresh callbacks while old promises remain pending.
    for kind in ("message", "draft"):
        if not any(cb[0] == kind and cb[1] == state.epoch for cb in state.pending) and state.epoch <= 2:
            already_completed = (
                state.history_owner is not None if kind == "message" else state.composer_owner is not None
            )
            if not already_completed:
                yield f"{kind} async load starts in epoch {state.epoch} for {state.current_room}", replace(
                    state,
                    pending=state.pending + ((kind, state.epoch, state.current_room),),
                )

    if state.epoch < 2:
        other = "room-b" if state.current_room == "room-a" else "room-a"
        yield "route key remounts the workspace in the other room and starts a new epoch", replace(
            state,
            current_room=other,
            epoch=state.epoch + 1,
            history_owner=None,
            composer_owner=None,
        )
        yield "explicit lock increments the session epoch and clears visible room state", replace(
            state,
            epoch=state.epoch + 1,
            history_owner=None,
            composer_owner=None,
        )

    for index, (kind, callback_epoch, room) in enumerate(state.pending):
        pending = state.pending[:index] + state.pending[index + 1:]
        current = callback_epoch == state.epoch and room == state.current_room
        write = current or mutate
        action = (
            f"epoch guard accepts current {kind} callback"
            if current and not mutate
            else f"mutation: stale {kind} callback writes after epoch {callback_epoch} is obsolete"
            if write and not current
            else f"epoch guard discards stale {kind} callback"
        )
        yield action, replace(
            state,
            pending=pending,
            history_owner=room if kind == "message" and write else state.history_owner,
            composer_owner=room if kind == "draft" and write else state.composer_owner,
        )


def old_epoch_messages_never_pollute_current_room(state: EpochState) -> bool:
    return state.history_owner is None or state.history_owner == state.current_room


def old_epoch_draft_restore_never_pollutes_current_room(state: EpochState) -> bool:
    return state.composer_owner is None or state.composer_owner == state.current_room


def fmt_epoch(state: EpochState) -> str:
    return (
        f"currentRoom={state.current_room}, epoch={state.epoch}, pending={state.pending}, "
        f"historyOwner={state.history_owner}, composerOwner={state.composer_owner}"
    )


def run_checks(*, mutate: bool = False):
    checks = []
    draft_specs = [
        (
            "a waiting-period draft is not silently lost across unlock cancellation, failure, relock, retry, or room switch",
            waiting_draft_is_not_silently_lost,
            "proved",
        ),
        (
            "a waiting-period draft never crosses from its origin room into another room",
            waiting_draft_never_crosses_rooms,
            "proved",
        ),
        (
            "a waiting-period draft is never written to storage as plaintext",
            waiting_draft_is_never_stored_as_plaintext,
            "proved",
        ),
    ]
    for name, predicate, real_expectation in draft_specs:
        result = bfs_check(
            model="waiting-draft-handoff",
            invariant=name,
            initial=(DRAFT_INITIAL,),
            successors=lambda s: draft_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_draft, "counterexample" if mutate else real_expectation))

    epoch_specs = [
        (
            "an old session/room epoch message callback never writes history into the current room",
            old_epoch_messages_never_pollute_current_room,
        ),
        (
            "an old composer epoch draft restore never writes text into the current room",
            old_epoch_draft_restore_never_pollutes_current_room,
        ),
    ]
    for name, predicate in epoch_specs:
        result = bfs_check(
            model="draft-session-epoch-isolation",
            invariant=name,
            initial=(EPOCH_INITIAL,),
            successors=lambda s: epoch_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_epoch, "counterexample" if mutate else "proved"))
    return checks
