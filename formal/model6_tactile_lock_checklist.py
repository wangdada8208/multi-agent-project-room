"""Model 6 — tactile lock convergence and encrypted-checklist zero plaintext.

Grounding (current real code):
- The tactile path waits 170ms in full motion, skips the animation and calls
  the same finish path immediately under reduced motion:
  frontend/src/components/room/E2eeBadge.tsx:17-29 and 77-87.
- The finish path is idempotent, removes ``parlor-room-locking``, and invokes
  the latest workspace lock callback exactly once for a sealing episode:
  E2eeBadge.tsx:63-75.
- Unmount cleanup uses that same finish path, so a pending tactile lock still
  synchronously invokes the lock callback while clearing timer and body class:
  E2eeBadge.tsx:89.
- The plaintext key survives room-component unmount in module/session state
  until ``lockXmtpIdentity`` runs: frontend/src/lib/xmtpUnlockSession.ts:3-17,
  38-53; the lock callback is the path that clears it in
  frontend/src/hooks/room/useXmtpSession.ts:146-155.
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
    mounted, _identity_locked, _plaintext_visible, requested, _timer, _locking, _callback = state
    # The real finish path is one synchronous boundary: remove the interaction
    # blocking class, then invoke the workspace lock that clears plaintext and
    # the key.
    return (
        mounted,
        True,
        False,
        requested,
        False,
        False,
        True,
    )


def lock_successors(state: LockState, *, mutate: bool = False) -> Iterable[tuple[str, LockState]]:
    mounted, identity_locked, plaintext_visible, requested, timer, locking, callback = state

    if mounted and not identity_locked and not requested:
        yield "user requests lock with reduced motion; finish runs synchronously", finish_lock(
            (mounted, identity_locked, plaintext_visible, True, timer, locking, callback),
        )
        yield "user requests lock with full motion; 170ms exit timer starts", (
            mounted, identity_locked, plaintext_visible, True, True, True, callback,
        )

    if mounted:
        # This is deliberately available both before and after a lock request.
        # React cleanup now reuses the same settlement path as the timer.  The
        # mutation models the old unload defect: it clears the timer but never
        # invokes the workspace lock callback, and it also leaks the body class.
        unmounted = (
            False,
            identity_locked,
            False,
            requested,
            False,
            locking if mutate else False,
            callback,
        )
        yield "room component unmounts before any pending tactile timer completes", (
            finish_lock(unmounted) if timer and not mutate else unmounted
        )

    if mounted and timer:
        yield "170ms tactile exit timer fires", finish_lock(state)

    if not mounted:
        # A remounted room restores plaintext whenever the module/session key
        # was never locked.  This is why cancelling the finish callback is not
        # equivalent to locking.  The mutation additionally models a broken
        # visibility gate that resurrects plaintext even after a real lock.
        yield "room component remounts with the still-current identity state", (
            True,
            identity_locked,
            not identity_locked or mutate,
            requested,
            False,
            locking,
            callback,
        )


def locking_class_never_survives_without_timer(state: LockState) -> bool:
    _mounted, _locked, _plaintext, _requested, timer, locking, _callback = state
    return timer or not locking


def requested_lock_converges_to_zero_plaintext(state: LockState) -> bool:
    _mounted, locked, plaintext, requested, timer, _locking, callback = state
    if not requested or timer:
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
            "every tactile lock request converges to locked zero-plaintext even across unmount",
            requested_lock_converges_to_zero_plaintext,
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
