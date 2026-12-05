"""Model 23 — four-stage E2EE unlock and unencrypted-room draft key isolation.

Grounding (current real code):

- The unlock component verifies or creates the passphrase-protected local vault
  before any key enters the room session: ``frontend/src/components/XmtpUnlock.tsx``
  and ``frontend/src/lib/xmtpLocalIdentity.ts``.
- The room session binds an XMTP client only after a key exists, synchronizes and
  proves the group active before history is read, and exposes decrypted history
  only through the visible-ready gate: ``frontend/src/hooks/room/useXmtpSession.ts``,
  ``frontend/src/hooks/room/useXmtpMessages.ts``, and
  ``frontend/src/hooks/room/useRoomWorkspace.ts``.
- Lock, cancellation, logout, and account invalidation clear key material plus
  visible plaintext and invalidate in-flight completions through session/lock
  generations: ``frontend/src/lib/xmtpUnlockSession.ts`` and the hooks above.
- Unencrypted-room drafts use a non-extractable IndexedDB HKDF key when IndexedDB
  is available, an ephemeral in-memory fallback otherwise, never an auth token,
  generation-scoped key material, and generation-fenced draft records:
  ``frontend/src/lib/encryptedDrafts.ts``.

Finite scope: one room membership, one account pair, at most three lock/session
invalidations, one in-flight client bind and one in-flight group sync, two draft
tabs, two rooms, and draft generations zero through two.  Plaintext is an ownership
label rather than message text; ciphertext readability is represented by whether
the current session generation and identity can open a record.  This is enough to
exercise incomplete-stage exposure, invalidation residue, token-derived keys,
retirement replay, stale-tab writes, and cross-room writes without browser timing
or unbounded strings.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

UnlockMutation = Literal[
    "none",
    "early-plaintext",
    "skip-active-check",
    "invalidation-keeps-plaintext",
]
DraftKeyMutation = Literal[
    "none",
    "auth-token-draft-key",
    "exportable-device-key",
    "logout-keeps-draft-key",
]
TabMutation = Literal[
    "none",
    "stale-tab-write-bypasses-generation",
    "cross-room-write",
]

MAX_UNLOCK_EPOCH = 3
MAX_DRAFT_GENERATION = 2

# ---------------------------------------------------------------------------
# Four-stage encrypted-room unlock and plaintext visibility
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class UnlockState:
    account: str
    phase: str  # locked | passphrase_verified | client_bound | group_synced_active | plaintext_visible
    member_active: bool
    epoch: int
    pending_client: int | None
    pending_sync: int | None
    key_available: bool
    decrypted_owner: str | None
    exposed_owner: str | None


UNLOCK_INITIAL = UnlockState(
    account="account-a",
    phase="locked",
    member_active=True,
    epoch=0,
    pending_client=None,
    pending_sync=None,
    key_available=False,
    decrypted_owner=None,
    exposed_owner=None,
)


def invalidate_unlock(state: UnlockState, reason: str, mutation: UnlockMutation) -> UnlockState:
    keep_plaintext = mutation == "invalidation-keeps-plaintext"
    account = "account-b" if reason == "account-switch" and state.account == "account-a" else state.account
    if reason == "account-switch" and state.account == "account-b":
        account = "account-a"
    return replace(
        state,
        account=account,
        phase="locked",
        epoch=state.epoch + 1,
        key_available=False,
        decrypted_owner=state.decrypted_owner if keep_plaintext else None,
        exposed_owner=state.exposed_owner if keep_plaintext else None,
    )


def unlock_steps(state: UnlockState, mutation: UnlockMutation) -> Iterable[tuple[str, UnlockState]]:
    if state.phase == "locked" and state.pending_client is None:
        yield "correct passphrase verifies the local vault and starts client binding", replace(
            state,
            phase="passphrase_verified",
            key_available=True,
            pending_client=state.epoch,
        )

    if state.pending_client is not None:
        current = (
            state.pending_client == state.epoch
            and state.phase == "passphrase_verified"
            and state.key_available
        )
        if current:
            yield "client binding completion is current and advances to client_bound", replace(
                state,
                phase="client_bound",
                pending_client=None,
                pending_sync=state.epoch,
            )
        else:
            yield "stale client binding completion is discarded by the epoch and key fence", replace(
                state,
                pending_client=None,
            )

    if state.pending_sync is not None:
        current = (
            state.pending_sync == state.epoch
            and state.phase == "client_bound"
            and state.key_available
        )
        if current and state.member_active:
            yield "group sync completion proves membership active and reaches group_synced_active", replace(
                state,
                phase="group_synced_active",
                pending_sync=None,
                decrypted_owner=state.account,
            )
        elif current and mutation == "skip-active-check":
            yield "mutation: group sync completion skips the active-membership check", replace(
                state,
                phase="group_synced_active",
                pending_sync=None,
                decrypted_owner=state.account,
            )
        elif current:
            yield "group sync completion fails closed because membership is not active", replace(
                state,
                phase="passphrase_verified",
                pending_sync=None,
            )
        else:
            yield "stale group sync completion is discarded by the epoch and key fence", replace(
                state,
                pending_sync=None,
            )

    if state.phase == "client_bound" and state.pending_sync is None:
        yield "client restarts group synchronization after a recoverable sync failure", replace(
            state,
            pending_sync=state.epoch,
        )

    if state.phase == "group_synced_active":
        if state.member_active:
            yield "ready active session exposes room plaintext only at plaintext_visible", replace(
                state,
                phase="plaintext_visible",
                decrypted_owner=state.account,
                exposed_owner=state.account,
            )
        elif mutation == "skip-active-check":
            yield "mutation: inactive member exposes room plaintext", replace(
                state,
                decrypted_owner=state.account,
                exposed_owner=state.account,
            )

    if mutation == "early-plaintext" and state.phase in ("passphrase_verified", "client_bound"):
        yield "mutation: plaintext is exposed before group_synced_active", replace(
            state,
            decrypted_owner=state.account,
            exposed_owner=state.account,
        )

    if state.member_active and state.epoch < MAX_UNLOCK_EPOCH:
        yield "member revocation closes the group, clears plaintext, and falls back before sync", replace(
            state,
            member_active=False,
            phase="passphrase_verified" if state.key_available else "locked",
            epoch=state.epoch + 1,
            decrypted_owner=None,
            exposed_owner=None,
        )

    if state.epoch < MAX_UNLOCK_EPOCH:
        if state.phase in ("passphrase_verified", "client_bound", "group_synced_active"):
            yield "user cancels the unlock handoff and returns to locked", invalidate_unlock(state, "cancel", mutation)
            yield "an unlock stage failure fails closed and returns to locked", invalidate_unlock(state, "failure", mutation)
        if state.key_available or state.decrypted_owner is not None or state.exposed_owner is not None:
            yield "explicit lock clears key material and readable plaintext", invalidate_unlock(state, "lock", mutation)
        yield "account switch invalidates the session and returns to locked", invalidate_unlock(state, "account-switch", mutation)


def incomplete_or_inactive_never_exposes_plaintext(state: UnlockState) -> bool:
    return state.exposed_owner is None or (state.phase == "plaintext_visible" and state.member_active)


def invalidation_leaves_no_readable_plaintext(state: UnlockState) -> bool:
    if state.phase == "locked" and (state.decrypted_owner is not None or state.exposed_owner is not None):
        return False
    if state.decrypted_owner is not None and state.decrypted_owner != state.account:
        return False
    if state.exposed_owner is not None and state.exposed_owner != state.account:
        return False
    return True


def fmt_unlock(state: UnlockState) -> str:
    return (
        f"account={state.account}, phase={state.phase}, memberActive={state.member_active}, "
        f"epoch={state.epoch}, pendingClient={state.pending_client}, pendingSync={state.pending_sync}, "
        f"key={state.key_available}, decryptedOwner={state.decrypted_owner}, exposedOwner={state.exposed_owner}"
    )

# ---------------------------------------------------------------------------
# Unencrypted-room draft key provenance, exportability, and retirement
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DraftKeyState:
    indexeddb_available: bool
    key_source: str  # none | device | memory | auth-token
    key_exportable: bool
    generation: int
    session_generation: int | None
    ciphertext_generation: int | None
    ciphertext_exists: bool
    retired: bool
    session_account: str
    recovered_after_retire: bool


def draft_key_initial(indexeddb_available: bool) -> DraftKeyState:
    return DraftKeyState(
        indexeddb_available=indexeddb_available,
        key_source="none",
        key_exportable=False,
        generation=0,
        session_generation=None,
        ciphertext_generation=None,
        ciphertext_exists=False,
        retired=False,
        session_account="account-a",
        recovered_after_retire=False,
    )


def draft_key_steps(state: DraftKeyState, mutation: DraftKeyMutation) -> Iterable[tuple[str, DraftKeyState]]:
    if state.key_source == "none":
        real_source = "device" if state.indexeddb_available else "memory"
        if mutation == "auth-token-draft-key":
            yield "mutation: unencrypted-room draft key is derived from the login auth token", replace(
                state,
                key_source="auth-token",
                session_generation=0,
            )
        else:
            exportable = mutation == "exportable-device-key" and state.indexeddb_available
            label = "mutation: IndexedDB draft root key is exportable" if exportable else (
                "IndexedDB stores a non-extractable device HKDF key" if state.indexeddb_available
                else "IndexedDB is unavailable and the draft root key stays memory-only"
            )
            yield label, replace(
                state,
                key_source=real_source,
                key_exportable=exportable,
                session_generation=0,
            )

    if state.key_source != "none" and state.ciphertext_generation is None:
        yield "user writes an unencrypted-room draft ciphertext under the current key generation", replace(
            state,
            ciphertext_generation=state.generation,
            ciphertext_exists=True,
        )

    if state.ciphertext_exists and not state.retired:
        if mutation == "logout-keeps-draft-key":
            yield "mutation: logout does not retire the draft key or rotate its generation", replace(
                state,
                retired=True,
            )
        else:
            yield "logout or account switch retires the draft key and advances its generation", replace(
                state,
                generation=min(state.generation + 1, MAX_DRAFT_GENERATION),
                session_generation=None,
                retired=True,
            )

    if state.retired and state.session_generation is None:
        yield "a new session derives draft material only from the current post-retirement generation", replace(
            state,
            session_generation=state.generation,
        )

    if state.retired and state.session_generation is not None and state.session_account == "account-a":
        yield "another account receives no key material for the retired identity draft", replace(
            state,
            session_account="account-b",
        )

    if state.ciphertext_exists and state.session_generation is not None:
        key_matches = state.session_generation == state.ciphertext_generation and state.session_account == "account-a"
        if key_matches and not state.recovered_after_retire:
            yield "session decrypts draft ciphertext only when identity and generation match", replace(
                state,
                recovered_after_retire=state.retired,
            )


def draft_key_never_comes_from_auth_token_and_is_not_exportable(state: DraftKeyState) -> bool:
    return state.key_source in ("none", "device", "memory") and not state.key_exportable


def retired_draft_ciphertext_is_not_readable_by_new_session(state: DraftKeyState) -> bool:
    return not state.recovered_after_retire


def fmt_key(state: DraftKeyState) -> str:
    return (
        f"idb={state.indexeddb_available}, source={state.key_source}, exportable={state.key_exportable}, "
        f"generation={state.generation}, sessionGeneration={state.session_generation}, "
        f"ciphertextGeneration={state.ciphertext_generation}, ciphertext={state.ciphertext_exists}, "
        f"retired={state.retired}, sessionAccount={state.session_account}, recoveredAfterRetire={state.recovered_after_retire}"
    )

# ---------------------------------------------------------------------------
# Cross-tab generation fencing and room-scoped draft writes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DraftRecord:
    origin_room: str
    stored_room: str
    generation: int


@dataclass(frozen=True)
class MultiTabState:
    generation: int
    records: tuple[DraftRecord, ...]
    tab0_generation: int | None
    tab0_room: str | None
    tab1_generation: int | None
    tab1_room: str | None
    stale_read: bool


MULTITAB_INITIAL = MultiTabState(
    generation=0,
    records=(),
    tab0_generation=None,
    tab0_room=None,
    tab1_generation=None,
    tab1_room=None,
    stale_read=False,
)


def other_room(room: str) -> str:
    return "room-b" if room == "room-a" else "room-a"


def sorted_records(records: Iterable[DraftRecord]) -> tuple[DraftRecord, ...]:
    return tuple(sorted(set(records), key=lambda item: (item.origin_room, item.stored_room, item.generation)))


def tab_handle(state: MultiTabState, tab: int) -> tuple[int | None, str | None]:
    return (state.tab0_generation, state.tab0_room) if tab == 0 else (state.tab1_generation, state.tab1_room)


def set_tab_handle(state: MultiTabState, tab: int, generation: int | None, room: str | None, **extra) -> MultiTabState:
    if tab == 0:
        return replace(state, tab0_generation=generation, tab0_room=room, **extra)
    return replace(state, tab1_generation=generation, tab1_room=room, **extra)


def multitab_steps(state: MultiTabState, mutation: TabMutation) -> Iterable[tuple[str, MultiTabState]]:
    for tab in (0, 1):
        generation, room = tab_handle(state, tab)
        if generation is None:
            yield f"tab {tab} opens the room-a draft at the current generation", set_tab_handle(
                state, tab, state.generation, "room-a",
            )
            continue

        generation_fence_accepts = generation == state.generation or mutation == "stale-tab-write-bypasses-generation"
        if generation_fence_accepts:
            stored_room = other_room(room) if mutation == "cross-room-write" else room
            record = DraftRecord(origin_room=room, stored_room=stored_room, generation=generation)
            if record not in state.records:
                label = (
                    f"mutation: stale tab {tab} writes without the generation fence"
                    if generation != state.generation
                    else f"mutation: tab {tab} writes room-a draft bytes into the other room"
                    if stored_room != room
                    else f"tab {tab} writes a generation-scoped draft revision in its own room"
                )
                yield label, set_tab_handle(
                    state, tab, generation, room,
                    records=sorted_records((*state.records, record)),
                )

    if state.generation < MAX_DRAFT_GENERATION:
        next_generation = state.generation + 1
        yield "retirement advances the durable generation and purges only older draft revisions", replace(
            state,
            generation=next_generation,
            records=sorted_records(record for record in state.records if record.generation >= next_generation),
        )

    stale_records = [record for record in state.records if record.generation < state.generation]
    if stale_records and mutation == "stale-tab-write-bypasses-generation" and not state.stale_read:
        yield "mutation: reader accepts a stale pre-retirement draft revision", replace(
            state,
            stale_read=True,
        )


def stale_tab_write_never_revives_retired_draft(state: MultiTabState) -> bool:
    return not state.stale_read


def draft_write_never_crosses_rooms(state: MultiTabState) -> bool:
    return all(record.origin_room == record.stored_room for record in state.records)


def fmt_multitab(state: MultiTabState) -> str:
    records = ",".join(f"{item.origin_room}->{item.stored_room}@g{item.generation}" for item in state.records) or "none"
    return (
        f"generation={state.generation}, records={records}, "
        f"tab0=({state.tab0_generation},{state.tab0_room}), tab1=({state.tab1_generation},{state.tab1_room}), "
        f"staleRead={state.stale_read}"
    )

# ---------------------------------------------------------------------------
# Harness registration
# ---------------------------------------------------------------------------


def _unlock_check(invariant: str, predicate, mutation: UnlockMutation = "none"):
    return bfs_check(
        model="e2ee-unlock-draft-isolation" if mutation == "none" else f"e2ee-unlock-draft-isolation/{mutation}",
        invariant=invariant,
        initial=(UNLOCK_INITIAL,),
        successors=lambda state: unlock_steps(state, mutation),
        holds=predicate,
    )


def _key_check(invariant: str, predicate, mutation: DraftKeyMutation = "none"):
    return bfs_check(
        model="unencrypted-draft-key-isolation" if mutation == "none" else f"unencrypted-draft-key-isolation/{mutation}",
        invariant=invariant,
        initial=(draft_key_initial(True), draft_key_initial(False)),
        successors=lambda state: draft_key_steps(state, mutation),
        holds=predicate,
    )


def _tab_check(invariant: str, predicate, mutation: TabMutation = "none"):
    return bfs_check(
        model="unencrypted-draft-multitab-fencing" if mutation == "none" else f"unencrypted-draft-multitab-fencing/{mutation}",
        invariant=invariant,
        initial=(MULTITAB_INITIAL,),
        successors=lambda state: multitab_steps(state, mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [
            (_unlock_check(
                "incomplete four-stage unlock or inactive membership never exposes room plaintext",
                incomplete_or_inactive_never_exposes_plaintext,
            ), fmt_unlock, "proved"),
            (_unlock_check(
                "cancel, lock, or account switch leaves no readable plaintext residue",
                invalidation_leaves_no_readable_plaintext,
            ), fmt_unlock, "proved"),
            (_key_check(
                "unencrypted-room draft key material never comes from authToken and is not exportable",
                draft_key_never_comes_from_auth_token_and_is_not_exportable,
            ), fmt_key, "proved"),
            (_key_check(
                "retired unencrypted-room draft ciphertext is not readable by a new session",
                retired_draft_ciphertext_is_not_readable_by_new_session,
            ), fmt_key, "proved"),
            (_tab_check(
                "stale tab writes never revive retired draft ciphertext as readable plaintext",
                stale_tab_write_never_revives_retired_draft,
            ), fmt_multitab, "proved"),
            (_tab_check(
                "concurrent draft writes never cross their room storage boundary",
                draft_write_never_crosses_rooms,
            ), fmt_multitab, "proved"),
        ]

    variants = (
        (
            "early-plaintext",
            "mutation exposing plaintext before group_synced_active violates the four-stage gate",
            incomplete_or_inactive_never_exposes_plaintext,
            "unlock",
        ),
        (
            "skip-active-check",
            "mutation skipping the active-member check exposes plaintext to inactive membership",
            incomplete_or_inactive_never_exposes_plaintext,
            "unlock",
        ),
        (
            "invalidation-keeps-plaintext",
            "mutation failing to clear plaintext on lock or account switch leaves readable residue",
            invalidation_leaves_no_readable_plaintext,
            "unlock",
        ),
        (
            "auth-token-draft-key",
            "mutation deriving the unencrypted-room draft key from authToken breaks key provenance",
            draft_key_never_comes_from_auth_token_and_is_not_exportable,
            "key",
        ),
        (
            "exportable-device-key",
            "mutation making the IndexedDB draft root key exportable breaks the key boundary",
            draft_key_never_comes_from_auth_token_and_is_not_exportable,
            "key",
        ),
        (
            "logout-keeps-draft-key",
            "mutation skipping logout key retirement lets a post-retirement session read old ciphertext",
            retired_draft_ciphertext_is_not_readable_by_new_session,
            "key",
        ),
        (
            "stale-tab-write-bypasses-generation",
            "mutation bypassing generation fencing revives a retired draft through a stale tab",
            stale_tab_write_never_revives_retired_draft,
            "tab",
        ),
        (
            "cross-room-write",
            "mutation dropping the room scope writes one room's draft into another room",
            draft_write_never_crosses_rooms,
            "tab",
        ),
    )
    checks = []
    for mutation, invariant, predicate, family in variants:
        if family == "unlock":
            checks.append((_unlock_check(invariant, predicate, mutation), fmt_unlock, "counterexample"))
        elif family == "key":
            checks.append((_key_check(invariant, predicate, mutation), fmt_key, "counterexample"))
        else:
            checks.append((_tab_check(invariant, predicate, mutation), fmt_multitab, "counterexample"))
    return checks
