"""Model 16 — atomic upload recovery and encrypted inbox retention.

Grounding (real code, Wave 58A/58C):

- ``write_upload_temp`` creates the hidden temporary file with mode 0600,
  fsyncs file bytes before success, and unlinks the temporary file on a
  controlled write failure: backend/app/files/storage.py.
- The upload route commits the ``room_files`` row before ``finalize_upload``;
  only then does ``os.replace`` publish the complete temporary file under its
  final name: backend/app/files/routes.py and backend/app/files/storage.py.
- ``reconcile_orphan_files`` publishes only a byte-size-exact temporary file
  for a committed record, keeps active final files, and treats repeated real
  runs as no-ops: backend/app/core/retention.py.
- ``RoomInbox`` encrypts v3 snapshots and per-event segments with
  AES-256-GCM.  Segment events bind filename and index as AAD, legacy v1/v2
  plaintext migrates through compaction, startup retention removes expired
  bodies, and authentication failure raises a corruption error instead of
  returning plaintext: workers/xmtp-member/src/roomInbox.ts.

Finite scope: one upload with partial/complete byte labels and the crash
points that ownership of the two commit points exposes; one inbox with one
fresh and one expired message label.  Bytes and ciphertext are labels here;
random-byte equality, Unicode round-trip and one-bit tamper coverage are the
property tests' job.  This model exhaustively checks the ordering and
fail-closed state machine those property tests cannot enumerate completely.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

UploadMutation = Literal["none", "publish-partial", "publish-uncommitted", "repeat-recovery"]
InboxMutation = Literal["none", "migrate-plaintext", "keep-expired", "drop-fresh", "accept-tamper"]


# ---------------------------------------------------------------------------
# Two-phase atomic upload and reconciliation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class UploadState:
    phase: str
    temp: str  # none / partial / complete
    final: str  # none / partial / complete
    db_committed: bool
    repeated_recovery: bool


UPLOAD_INITIAL = UploadState(
    phase="idle",
    temp="none",
    final="none",
    db_committed=False,
    repeated_recovery=False,
)

TERMINAL_UPLOAD_PHASES = {"write-failed", "cleaned", "published", "recovered"}


def upload_steps(state: UploadState, mutation: UploadMutation) -> Iterable[tuple[str, UploadState]]:
    if state.phase == "idle":
        yield "upload starts: first bytes land only in a hidden same-directory temporary file", replace(
            state, phase="writing", temp="partial",
        )
        return

    if state.phase == "writing":
        yield "all chunks flush and fsync succeeds; temporary bytes become complete but invisible", replace(
            state, phase="temp-ready", temp="complete",
        )
        yield "controlled write/fsync failure closes and unlinks the temporary file", replace(
            state, phase="write-failed", temp="none",
        )
        yield "hard crash after a partial chunk leaves only hidden partial temporary bytes", replace(
            state, phase="crashed-write", temp="partial",
        )
        if mutation == "publish-partial":
            yield "mutation: partial temporary bytes are copied directly to the final visible name", replace(
                state, phase="published", temp="none", final="partial",
            )
        return

    if state.phase == "temp-ready":
        yield "database row commit succeeds while bytes remain hidden", replace(
            state, phase="db-committed", db_committed=True,
        )
        yield "database commit failure rolls back and unlinks the complete temporary file", replace(
            state, phase="write-failed", temp="none",
        )
        yield "crash after fsync but before database commit leaves a complete hidden temporary file", replace(
            state, phase="crashed-precommit",
        )
        return

    if state.phase == "db-committed":
        yield "atomic os.replace publishes exactly the fsynced temporary bytes", replace(
            state, phase="published", temp="none", final="complete",
        )
        yield "os.replace fails before the rename; the complete temporary file remains hidden", replace(
            state, phase="crashed-postcommit",
        )
        yield "crash after database commit and before rename leaves a committed hidden temporary file", replace(
            state, phase="crashed-postcommit",
        )
        return

    if state.phase == "crashed-write":
        yield "reconciliation recognizes an incomplete temporary file and deletes it without publishing", replace(
            state, phase="cleaned", temp="none",
        )
        if mutation == "publish-partial":
            yield "mutation: reconciliation publishes partial bytes as the final file", replace(
                state, phase="recovered", temp="none", final="partial",
            )
        return

    if state.phase == "crashed-precommit":
        yield "reconciliation deletes a complete but uncommitted temporary file after its grace window", replace(
            state, phase="cleaned", temp="none",
        )
        if mutation == "publish-uncommitted":
            yield "mutation: reconciliation publishes a complete temporary file without a committed database row", replace(
                state, phase="recovered", temp="none", final="complete",
            )
        return

    if state.phase == "crashed-postcommit":
        yield "first reconciliation publishes the byte-exact temporary file for the committed row", replace(
            state, phase="recovered", temp="none", final="complete",
        )
        return

    if state.phase in TERMINAL_UPLOAD_PHASES:
        yield "subsequent reconciliation observes the converged state and performs no recovery write", state
        if mutation == "repeat-recovery":
            yield "mutation: a second reconciliation repeats the recovery write", replace(
                state, repeated_recovery=True,
            )


def final_is_never_partial(state: UploadState) -> bool:
    return state.final != "partial"


def visible_complete_file_requires_committed_row(state: UploadState) -> bool:
    return state.final != "complete" or state.db_committed


def recovery_never_repeats_after_convergence(state: UploadState) -> bool:
    return not state.repeated_recovery


def fmt_upload(state: UploadState) -> str:
    return (
        f"phase={state.phase}, temp={state.temp}, final={state.final}, "
        f"dbCommitted={state.db_committed}, repeatedRecovery={state.repeated_recovery}"
    )


# ---------------------------------------------------------------------------
# Encrypted inbox migration, retention pruning, and tamper fail-closed boundary
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InboxState:
    phase: str  # empty / legacy / migrated / pruned
    disk_plaintext: bool
    disk_ciphertext: bool
    fresh_present: bool
    expired_present: bool
    tampered: bool
    plaintext_output: bool


INBOX_INITIAL = InboxState(
    phase="empty",
    disk_plaintext=False,
    disk_ciphertext=False,
    fresh_present=False,
    expired_present=False,
    tampered=False,
    plaintext_output=False,
)

ATTACKS = (
    "one ciphertext byte flips",
    "one IV byte flips",
    "one authentication-tag byte flips",
    "the segment filename/index AAD changes",
    "a segment from another room key replaces this segment",
)


def inbox_steps(state: InboxState, mutation: InboxMutation) -> Iterable[tuple[str, InboxState]]:
    if state.phase == "empty":
        yield "legacy v1/v2 plaintext inbox input contains one fresh and one expired event", replace(
            state,
            phase="legacy",
            disk_plaintext=True,
            fresh_present=True,
            expired_present=True,
        )
        return

    if state.phase == "legacy":
        if not state.disk_ciphertext:
            yield "an authentic v3 AES-GCM segment already exists in the mixed upgrade tree", replace(
                state, disk_ciphertext=True,
            )
        migration_plaintext = mutation == "migrate-plaintext"
        action = (
            "mutation: migration copies legacy plaintext into the v3 store"
            if migration_plaintext
            else "startup migration decrypts legacy input, compacts AES-GCM v3, and deletes plaintext files"
        )
        yield action, replace(
            state,
            phase="migrated",
            disk_plaintext=migration_plaintext,
            disk_ciphertext=True,
        )
        return

    if state.phase == "migrated":
        keep_expired = mutation == "keep-expired"
        drop_fresh = mutation == "drop-fresh"
        action = "startup retention applies the seven-day cutoff and compacts the encrypted snapshot"
        if keep_expired:
            action = "mutation: retention leaves an expired event in the compacted snapshot"
        elif drop_fresh:
            action = "mutation: retention deletes a fresh in-window event"
        yield action, replace(
            state,
            phase="pruned",
            fresh_present=False if drop_fresh else state.fresh_present,
            expired_present=True if keep_expired else False,
        )

    if state.phase in {"migrated", "pruned"}:
        if not state.tampered:
            for attack in ATTACKS:
                yield f"attacker tampers with persisted inbox data: {attack}", replace(state, tampered=True)
        elif mutation == "accept-tamper":
            yield "mutation: corrupted ciphertext is accepted and returned as plaintext", replace(
                state, plaintext_output=True,
            )
        else:
            yield "open rejects the authentication/AAD/key failure closed and returns no message plaintext", state


def migrated_v3_store_has_no_plaintext_at_rest(state: InboxState) -> bool:
    return state.phase not in {"migrated", "pruned"} or not state.disk_plaintext


def pruning_erases_expired_and_preserves_fresh(state: InboxState) -> bool:
    return state.phase != "pruned" or (state.fresh_present and not state.expired_present)


def tampering_never_opens_as_plaintext(state: InboxState) -> bool:
    return not state.plaintext_output


def fmt_inbox(state: InboxState) -> str:
    return (
        f"phase={state.phase}, diskPlaintext={state.disk_plaintext}, diskCiphertext={state.disk_ciphertext}, "
        f"fresh={state.fresh_present}, expired={state.expired_present}, tampered={state.tampered}, "
        f"plaintextOutput={state.plaintext_output}"
    )


def run_checks(*, mutate: bool = False):
    checks = []
    upload_rules = (
        ("a visible final upload is never a partial byte sequence", final_is_never_partial, ("publish-partial",)),
        ("a visible complete upload always has a committed database row", visible_complete_file_requires_committed_row,
         ("publish-uncommitted",)),
        ("after convergence a second reconciliation performs zero recovery writes", recovery_never_repeats_after_convergence,
         ("repeat-recovery",)),
    )
    for invariant, holds, mutations in upload_rules:
        for mutation in mutations if mutate else ("none",):
            result = bfs_check(
                model="atomic-upload-recovery" if mutation == "none" else f"atomic-upload-recovery/{mutation}",
                invariant=invariant,
                initial=(UPLOAD_INITIAL,),
                successors=lambda state: upload_steps(state, mutation),
                holds=holds,
            )
            checks.append((result, fmt_upload, "counterexample" if mutate else "proved"))

    inbox_rules = (
        ("migrated v3 inbox persistence contains no plaintext event bodies", migrated_v3_store_has_no_plaintext_at_rest,
         ("migrate-plaintext",)),
        ("seven-day pruning erases every expired event and preserves every fresh event", pruning_erases_expired_and_preserves_fresh,
         ("keep-expired", "drop-fresh")),
        ("ciphertext, IV, tag, AAD, and cross-room tampering are fail-closed", tampering_never_opens_as_plaintext,
         ("accept-tamper",)),
    )
    for invariant, holds, mutations in inbox_rules:
        for mutation in mutations if mutate else ("none",):
            result = bfs_check(
                model="encrypted-inbox-retention" if mutation == "none" else f"encrypted-inbox-retention/{mutation}",
                invariant=invariant,
                initial=(INBOX_INITIAL,),
                successors=lambda state: inbox_steps(state, mutation),
                holds=holds,
            )
            checks.append((result, fmt_inbox, "counterexample" if mutate else "proved"))
    return checks
