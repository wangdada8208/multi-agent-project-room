"""Model 6 — tactile lock convergence and encrypted-checklist zero plaintext.

Grounding (current real code):
- ``beginLock`` calls the workspace lock synchronously for both motion modes.
  The optional 170ms timer only removes the tactile class. Unmount also clears
  the timer and class: frontend/src/components/room/E2eeBadge.tsx.
- The plaintext key survives room remount in page memory until the invalidation
  boundary clears it: frontend/src/lib/xmtpUnlockSession.ts.
- Checklist persistence writes exactly the ``{v, iv, ct}`` AES-GCM record to
  scoped browser storage: frontend/src/lib/encryptedRoomChecklist.ts:115-145.
  Locked saves return false: 120-123.  The hook locks its scope when key
  material disappears: frontend/src/hooks/room/useRoomChecklist.ts:454-461.

Finite scope: one badge instance, one lock request, one unmount/remount cycle,
one checklist scope, one plaintext item, and one of each write surface.  The
network is not part of the checklist model because the inspected module has no
network call; the mutation introduces one as a non-vacuity witness.
"""
from __future__ import annotations

from typing import Iterable

from modelcheck import bfs_check

# ---------------------------------------------------------------------------
# Tactile lock state machine
# ---------------------------------------------------------------------------

LockState = tuple[
    bool,  # badge/room component mounted
    bool,  # XMTP identity key is locked
    bool,  # decrypted room plaintext is visible in the mounted UI
    bool,  # user requested this lock episode
    bool,  # the 170ms completion timer is still pending
    bool,  # body has class parlor-room-locking
    bool,  # the workspace lock callback fired
]

LOCK_INITIAL: LockState = (True, False, True, False, False, False, False)


def finish_lock(state: LockState) -> LockState:
    mounted, identity_locked, plaintext_visible, requested, _timer, _locking, callback = state
    return mounted, identity_locked, plaintext_visible, requested, False, False, callback


def lock_successors(state: LockState, *, mutate: bool = False) -> Iterable[tuple[str, LockState]]:
    mounted, identity_locked, plaintext_visible, requested, timer, locking, callback = state

    if mounted and not identity_locked and not requested:
        yield "user requests lock with reduced motion; key clears immediately", (
            mounted, True, False, True, False, False, True,
        )
        yield "user requests lock with full motion; only the visual exit waits", (
            mounted, not mutate, mutate, True, True, True, not mutate,
        )

    if mounted:
        yield "room component unmounts and clears the visual timer", (
            False, identity_locked, False, requested, False, locking if mutate else False, callback,
        )

    if mounted and timer:
        yield "170ms tactile exit timer fires", finish_lock(state)

    if not mounted:
        yield "room component remounts with the still-current identity state", (
            True, identity_locked, not identity_locked or mutate, requested, False, locking, callback,
        )


def locking_class_never_survives_without_timer(state: LockState) -> bool:
    _mounted, _locked, _plaintext, _requested, timer, locking, _callback = state
    return timer or not locking


def requested_lock_immediately_clears_plaintext(state: LockState) -> bool:
    _mounted, locked, plaintext, requested, _timer, _locking, callback = state
    if not requested:
        return True
    return locked and callback and not plaintext


def locked_identity_has_no_visible_plaintext(state: LockState) -> bool:
    _mounted, locked, plaintext, _requested, _timer, _locking, _callback = state
    return not locked or not plaintext


def fmt_lock(state: LockState) -> str:
    mounted, locked, plaintext, requested, timer, locking, callback = state
    return (
        f"mounted={mounted}, identityLocked={locked}, plaintextVisible={plaintext}, "
        f"lockRequested={requested}, timerPending={timer}, lockingClass={locking}, lockCallback={callback}"
    )


# ---------------------------------------------------------------------------
# Checklist zero-plaintext dataflow
# ---------------------------------------------------------------------------

CIPHER_KEYS = ("ct", "iv", "v")

ChecklistState = tuple[
    bool,                    # key material is available in memory
    bool,                    # plaintext checklist item is visible/live in memory
    tuple[str, ...] | None,  # keys of the browser-storage record, None means absent
    tuple[str, ...] | None,  # keys of a Hub-bound body, None means nothing was sent
    bool,                    # a write succeeded while locked
]

CHECKLIST_INITIAL: ChecklistState = (False, False, None, None, False)


def checklist_successors(state: ChecklistState, *, mutate: bool = False) -> Iterable[tuple[str, ChecklistState]]:
    key, memory_plaintext, storage_keys, hub_keys, locked_write = state

    if not key:
        yield "user unlocks the room identity; key material exists only in memory", (
            True, memory_plaintext, storage_keys, hub_keys, locked_write,
        )

    if key and not memory_plaintext:
        yield "user writes a plaintext checklist item in live memory", (
            key, True, storage_keys, hub_keys, locked_write,
        )

    if key and memory_plaintext:
        yield "save encrypts the item with AES-GCM and stores only keys ct/iv/v", (
            key, memory_plaintext, CIPHER_KEYS, hub_keys, locked_write,
        )

    if key:
        # ``useRoomChecklist`` locks the scope and drops key material.  The
        # mutation leaves plaintext live after lock.
        yield "identity locks; the checklist scope drops key material and live plaintext", (
            False, memory_plaintext if mutate else False, storage_keys, hub_keys, locked_write,
        )

    if not key:
        # Direct storage API misuse is still rejected by the real boundary
        # because keyMaterial is absent.  Mutation makes that write succeed.
        if mutate and not locked_write:
            yield "mutation: locked checklist save succeeds", (
                key, memory_plaintext, CIPHER_KEYS, hub_keys, True,
            )
        else:
            yield "locked checklist save is rejected and writes nothing", state

    if mutate and key and memory_plaintext and storage_keys != ("ct", "plaintext", "v"):
        yield "mutation: checklist writes plaintext beside the ciphertext fields", (
            key, memory_plaintext, ("ct", "plaintext", "v"), hub_keys, locked_write,
        )

    if mutate and key and memory_plaintext and hub_keys is None:
        yield "mutation: checklist plaintext is posted to Hub", (
            key, memory_plaintext, storage_keys, ("plaintext",), locked_write,
        )


def checklist_storage_and_hub_have_no_plaintext(state: ChecklistState) -> bool:
    _key, _memory, storage_keys, hub_keys, _locked_write = state
    return (storage_keys is None or tuple(sorted(storage_keys)) == CIPHER_KEYS) and hub_keys is None


def locked_checklist_cannot_write(state: ChecklistState) -> bool:
    return not state[4]


def lock_clears_live_checklist_plaintext(state: ChecklistState) -> bool:
    key, memory_plaintext, _storage, _hub, _locked_write = state
    return key or not memory_plaintext


def fmt_checklist(state: ChecklistState) -> str:
    key, memory_plaintext, storage_keys, hub_keys, locked_write = state
    return (
        f"keyUnlocked={key}, memoryPlaintext={memory_plaintext}, storageKeys={storage_keys}, "
        f"hubKeys={hub_keys}, lockedWrite={locked_write}"
    )


def run_checks(*, mutate: bool = False):
    checks = []
    lock_specs = [
        (
            "parlor-room-locking never survives after the 170ms timer or unmount cleanup",
            locking_class_never_survives_without_timer,
            "counterexample" if mutate else "proved",
        ),
        (
            "every tactile lock request immediately establishes the zero-plaintext boundary",
            requested_lock_immediately_clears_plaintext,
            "counterexample" if mutate else "proved",
        ),
        (
            "a locked identity never leaves decrypted room plaintext visible",
            locked_identity_has_no_visible_plaintext,
            "counterexample" if mutate else "proved",
        ),
    ]
    for name, predicate, expectation in lock_specs:
        result = bfs_check(
            model="tactile-lock-convergence",
            invariant=name,
            initial=(LOCK_INITIAL,),
            successors=lambda s: lock_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_lock, expectation))

    checklist_specs = [
        (
            "encrypted checklist storage is exactly ct/iv/v ciphertext and no checklist plaintext reaches Hub",
            checklist_storage_and_hub_have_no_plaintext,
        ),
        (
            "a locked checklist cannot perform a successful write",
            locked_checklist_cannot_write,
        ),
        (
            "locking the identity clears live checklist plaintext and key material",
            lock_clears_live_checklist_plaintext,
        ),
    ]
    for name, predicate in checklist_specs:
        result = bfs_check(
            model="tactile-lock-and-checklist-zero-plaintext",
            invariant=name,
            initial=(CHECKLIST_INITIAL,),
            successors=lambda s: checklist_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_checklist, "counterexample" if mutate else "proved"))
    return checks
