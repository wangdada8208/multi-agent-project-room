"""Model 46 — no-follow durable state, corrupt-store fail-closed loading, and pairing cleanup.

Grounding (real source at the Wave 103A base, origin/main after Wave 102A):

- ``workers/xmtp-member/src/secureFile.ts`` opens durable state reads with
  ``O_RDONLY | O_NOFOLLOW`` and ledger appends with
  ``O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW``.  Both paths validate the
  already-opened handle with ``fstat``.  The append path writes, fsyncs, and
  repairs mode 0600 on that same opened inode.  ``accounts.ts``,
  ``consentQueue.ts``, ``ledger.ts``, ``outgoingRequests.ts``, ``revocations.ts``,
  ``triggers.ts``, ``inbox.ts``, and ``taskStore.ts`` all consume the read primitive.
- ``workers/xmtp-member/src/roomInbox.ts``, ``helper/seats.ts``, and
  ``helper/up.ts`` use path metadata checks around room inbox keys/snapshots/segments,
  seat records/directories, and helper configuration.  Those checks are modeled as
  static-object validation.  They are not claimed to be the same-inode no-follow
  primitive; that distinction is explicit in the finite scope below.
- ``workers/xmtp-member/src/inbox.ts`` and ``taskStore.ts`` reject malformed JSON,
  non-array JSON, and malformed records before any write.  Valid state remains
  bounded by the persisted inbox/task caps and the 64-entry round-history cap.
- ``workers/xmtp-member/src/pairingCredentials.ts`` rewrites a revoked seat's
  ``.env`` only after matching seat and token ownership, removes routing metadata,
  preserves unrelated configuration, verifies that the original bytes are unchanged,
  and only then atomically renames the replacement.  ``workers/xmtp-member/src/cliJoin.ts``
  deletes an old ``XMTP_GROUP_ID`` when a successful re-registration returns no group.

Finite scope and honesty boundary: filesystem objects are symbolic regular files,
missing paths, symlinks, FIFOs, and directories.  The model is a safety model: it
proves whether controlled bytes or writes cross the object boundary.  POSIX FIFO
opens can block before returning a handle; that availability/liveness behavior is
outside the finite transition system.  Once an open completes, the modeled
``fstat`` ordering is exact.  Path metadata checks in room inbox, seats, and helper
configuration are modeled for the object observed at the check; this model does not
claim that those lstat/read sequences are the same-inode race elimination implemented
by ``appendStateFileNoFollow``.  Environment files are represented by the security-relevant
assignments and comments in the fixtures, not by every possible whitespace layout.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from modelcheck import bfs_check

NOFOLLOW_MODEL = "member-nofollow-state-reads-and-same-inode-ledger-append"
DURABLE_MODEL = "member-corrupt-inbox-and-taskstore-fail-closed"
ROUTING_MODEL = "member-cross-seat-revocation-and-rejoin-routing-cleanup"

NofollowMutation = Literal[
    "none",
    "nofollow-removed",
    "isfile-check-removed",
    "eloop-as-enoent",
    "ledger-reopen-after-read",
    "seat-dir-lstat-removed",
]
DurableMutation = Literal[
    "none",
    "nonarray-as-empty",
    "task-load-catch-clears",
    "task-record-validation-removed",
    "corrupt-load-allows-replay",
]
RoutingMutation = Literal[
    "none",
    "revocation-keeps-routing",
    "rejoin-keeps-stale-group",
    "revocation-skips-seat-match",
    "revocation-erases-unrelated",
]

MAX_INBOX_ENTRIES = 1_000
MAX_TASK_RECORDS = 1_000
MAX_TASK_ROUND_HISTORY = 64


# ── Machine 1: no-follow reads, protected local artifacts, same-inode ledger append ──


SECURE_READ_CONSUMERS = (
    "accounts.ts",
    "consentQueue.ts",
    "ledger.ts",
    "outgoingRequests.ts",
    "revocations.ts",
    "triggers.ts",
    "inbox.ts",
    "taskStore.ts",
)
READ_OBJECT_KINDS = ("missing", "regular", "symlink", "fifo", "directory")


@dataclass(frozen=True)
class SecureReadState:
    scenario: str
    consumer: str
    object_kind: str
    stage: str = "entry"  # entry / opened / validated / terminal
    events: tuple[str, ...] = ()
    terminal: bool = False
    outcome: str = ""  # null / text / error
    error: str = ""
    null_returned: bool = False
    followed_symlink: bool = False
    open_completed: bool = False
    fstat_checked: bool = False
    regular_validation_honest: bool = False
    read_called: bool = False
    inside_bytes: int = 0
    external_bytes: int = 0
    nonregular_bytes: int = 0


def _secure_read_initial() -> tuple[SecureReadState, ...]:
    return tuple(
        SecureReadState(f"{consumer}:{kind}", consumer, kind)
        for consumer in SECURE_READ_CONSUMERS
        for kind in READ_OBJECT_KINDS
    )


SECURE_READ_INITIAL = _secure_read_initial()


def _secure_read_terminal(state: SecureReadState, events: tuple[str, ...], outcome: str, error: str, **updates) -> SecureReadState:
    return replace(state, stage="terminal", events=events, terminal=True, outcome=outcome, error=error, **updates)


def _secure_read_steps(state: SecureReadState, mutation: NofollowMutation):
    if state.terminal:
        return []

    if state.stage == "entry":
        events = state.events + ("open",)
        if state.object_kind == "missing":
            return [(
                "open raises ENOENT and only that errno becomes the cold-start null result",
                _secure_read_terminal(
                    state,
                    events + ("errno-ENOENT", "return-null"),
                    "null",
                    "",
                    null_returned=True,
                ),
            )]
        if state.object_kind == "symlink":
            if mutation == "nofollow-removed":
                return [(
                    "mutation: removing O_NOFOLLOW follows the symlink to the tree-external target",
                    replace(
                        state,
                        stage="opened",
                        events=events + ("open-follows-symlink",),
                        followed_symlink=True,
                        open_completed=True,
                    ),
                )]
            if mutation == "eloop-as-enoent":
                return [(
                    "mutation: ELOOP is misclassified as ENOENT and becomes a cold-start null",
                    _secure_read_terminal(
                        state,
                        events + ("errno-ELOOP", "misclassify-as-ENOENT", "return-null"),
                        "null",
                        "",
                        null_returned=True,
                    ),
                )]
            return [(
                "O_NOFOLLOW makes the symlink open fail with ELOOP before any content operation",
                _secure_read_terminal(
                    state,
                    events + ("errno-ELOOP", "throw-symlink-refusal"),
                    "error",
                    "symlink-refused",
                ),
            )]
        return [(
            "the state object is opened without following a final symlink",
            replace(
                state,
                stage="opened",
                events=events + ("open-completed",),
                open_completed=True,
            ),
        )]

    if state.stage == "opened":
        events = state.events + ("fstat",)
        if mutation == "isfile-check-removed":
            return [(
                "mutation: the regular-file fstat validation is skipped",
                replace(
                    state,
                    stage="validated",
                    events=events + ("skip-isfile-check",),
                    fstat_checked=False,
                    regular_validation_honest=False,
                ),
            )]
        actual_regular = state.object_kind == "regular" or state.followed_symlink
        if not actual_regular:
            return [(
                "fstat observes a non-regular object and the state read is refused before readFile",
                _secure_read_terminal(
                    state,
                    events + ("throw-not-regular",),
                    "error",
                    "not-regular-refused",
                    fstat_checked=True,
                    regular_validation_honest=False,
                ),
            )]
        return [(
            "fstat validates the opened object as a regular file",
            replace(
                state,
                stage="validated",
                events=events + ("isfile-passed",),
                fstat_checked=True,
                regular_validation_honest=True,
            ),
        )]

    if state.stage == "validated":
        if state.followed_symlink:
            return [(
                "the mutation consumes bytes from the tree-external symlink target",
                _secure_read_terminal(
                    state,
                    state.events + ("readFile", "return-text"),
                    "text",
                    "",
                    read_called=True,
                    external_bytes=23,
                ),
            )]
        if state.object_kind in {"fifo", "directory"}:
            return [(
                "the mutation treats a FIFO or directory as state content",
                _secure_read_terminal(
                    state,
                    state.events + ("readFile", "return-nonregular-content"),
                    "text",
                    "",
                    read_called=True,
                    nonregular_bytes=17,
                ),
            )]
        return [(
            "only the validated regular state file is read and returned",
            _secure_read_terminal(
                state,
                state.events + ("readFile", "return-text"),
                "text",
                "",
                read_called=True,
                inside_bytes=29,
            ),
        )]

    return []


@dataclass(frozen=True)
class ArtifactFixture:
    artifact: str  # room-key / room-snapshot / room-segment / seat-record / helper-config
    object_kind: str  # missing / regular / symlink / fifo / directory
    mode: str = "private"  # private / open
    parent: str = "normal"  # normal / symlink-dir / open-dir


ARTIFACT_FIXTURES = {
    "room-key-valid": ArtifactFixture("room-key", "regular"),
    "room-key-missing": ArtifactFixture("room-key", "missing"),
    "room-key-symlink": ArtifactFixture("room-key", "symlink"),
    "room-key-fifo": ArtifactFixture("room-key", "fifo"),
    "room-key-open-permission": ArtifactFixture("room-key", "regular", mode="open"),
    "room-snapshot-valid": ArtifactFixture("room-snapshot", "regular"),
    "room-snapshot-symlink": ArtifactFixture("room-snapshot", "symlink"),
    "room-snapshot-directory": ArtifactFixture("room-snapshot", "directory"),
    "room-snapshot-open-permission": ArtifactFixture("room-snapshot", "regular", mode="open"),
    "room-segment-valid": ArtifactFixture("room-segment", "regular"),
    "room-segment-symlink": ArtifactFixture("room-segment", "symlink"),
    "room-segment-fifo": ArtifactFixture("room-segment", "fifo"),
    "room-segment-open-permission": ArtifactFixture("room-segment", "regular", mode="open"),
    "seat-record-valid": ArtifactFixture("seat-record", "regular"),
    "seat-record-symlink": ArtifactFixture("seat-record", "symlink"),
    "seat-record-fifo": ArtifactFixture("seat-record", "fifo"),
    "seat-record-open-permission": ArtifactFixture("seat-record", "regular", mode="open"),
    "seat-record-via-symlink-directory": ArtifactFixture("seat-record", "regular", parent="symlink-dir"),
    "seat-record-via-open-directory": ArtifactFixture("seat-record", "regular", parent="open-dir"),
    "helper-config-valid": ArtifactFixture("helper-config", "regular"),
    "helper-config-symlink": ArtifactFixture("helper-config", "symlink"),
    "helper-config-fifo": ArtifactFixture("helper-config", "fifo"),
    "helper-config-open-permission": ArtifactFixture("helper-config", "regular", mode="open"),
}


@dataclass(frozen=True)
class ProtectedArtifactState:
    scenario: str
    stage: str = "entry"  # entry / terminal
    events: tuple[str, ...] = ()
    terminal: bool = False
    outcome: str = ""  # accepted / missing / null / created / error
    error: str = ""
    artifact_accepted: bool = False
    external_bytes: int = 0
    inside_bytes: int = 0
    atomic_create: bool = False
    unsafe_write: bool = False


PROTECTED_ARTIFACT_INITIAL = tuple(ProtectedArtifactState(name) for name in ARTIFACT_FIXTURES)


def _artifact_terminal(state: ProtectedArtifactState, events: tuple[str, ...], outcome: str, error: str, **updates) -> ProtectedArtifactState:
    return replace(state, stage="terminal", events=events, terminal=True, outcome=outcome, error=error, **updates)


def _protected_artifact_steps(state: ProtectedArtifactState, mutation: NofollowMutation):
    if state.terminal:
        return []
    fixture = ARTIFACT_FIXTURES[state.scenario]
    events = state.events + ("lstat",)

    if fixture.object_kind == "missing":
        if fixture.artifact == "room-key":
            return [(
                "a missing room inbox key is created through the atomic private write path",
                _artifact_terminal(
                    state,
                    events + ("missing", "atomic-create-0600"),
                    "created",
                    "",
                    atomic_create=True,
                ),
            )]
        return [(
            "a missing artifact is the only absent cold-start outcome",
            _artifact_terminal(state, events + ("missing", "return-absent"), "missing", ""),
        )]

    if fixture.object_kind == "symlink":
        return [(
            "the lstat metadata identifies a symlink and refuses the artifact before content use",
            _artifact_terminal(state, events + ("symlink", "throw-insecure-artifact"), "error", "symlink-refused"),
        )]

    if fixture.object_kind in {"fifo", "directory"}:
        absent_safe = fixture.artifact in {"seat-record", "helper-config"}
        outcome = "null" if absent_safe else "error"
        error = "" if absent_safe else "not-regular-refused"
        action = (
            "a non-regular seat or helper artifact is treated as absent without consuming it"
            if absent_safe else
            "a non-regular room inbox artifact is refused before content use"
        )
        return [(
            action,
            _artifact_terminal(state, events + ("non-regular", "no-content-use"), outcome, error),
        )]

    if fixture.mode == "open" or fixture.parent == "open-dir":
        return [(
            "group or other permission bits refuse the secret-bearing artifact before content use",
            _artifact_terminal(state, events + ("permission-bits-open", "throw-insecure-permissions"), "error", "permissions-refused"),
        )]

    if fixture.parent == "symlink-dir":
        if mutation == "seat-dir-lstat-removed":
            return [(
                "mutation: removing the seat directory lstat follows the directory alias and reads the outside seat record",
                _artifact_terminal(
                    state,
                    events + ("parent-symlink-skipped", "readFile"),
                    "accepted",
                    "",
                    artifact_accepted=True,
                    external_bytes=31,
                ),
            )]
        return [(
            "the seat directory lstat rejects a directory symlink before the seat record is read",
            _artifact_terminal(state, events + ("parent-symlink", "throw-insecure-seat-directory"), "error", "symlink-refused"),
        )]

    return [(
        "a private regular artifact passes metadata validation and only inside bytes are used",
        _artifact_terminal(
            state,
            events + ("regular-private", "readFile"),
            "accepted",
            "",
            artifact_accepted=True,
            inside_bytes=19,
        ),
    )]


@dataclass(frozen=True)
class LedgerFixture:
    initial: str  # existing / missing
    race: str  # none / symlink / fifo / directory


LEDGER_FIXTURES = {
    "ledger-existing-clean": LedgerFixture("existing", "none"),
    "ledger-missing-clean": LedgerFixture("missing", "none"),
    "ledger-race-symlink": LedgerFixture("existing", "symlink"),
    "ledger-race-fifo": LedgerFixture("existing", "fifo"),
    "ledger-race-directory": LedgerFixture("existing", "directory"),
}


@dataclass(frozen=True)
class LedgerAppendState:
    scenario: str
    stage: str = "read-head"  # read-head / race-window / opened / validated / written / synced / chmodded / terminal
    events: tuple[str, ...] = ()
    terminal: bool = False
    outcome: str = ""  # appended / error
    error: str = ""
    current_object: str = ""
    head_seq: int = 0
    append_seq: int = 0
    prev_hash: str = ""
    open_inode: str = ""
    validated_inode: str = ""
    write_inode: str = ""
    sync_inode: str = ""
    chmod_inode: str = ""
    intended_write_bytes: int = 0
    external_write_bytes: int = 0
    nonregular_write_bytes: int = 0
    fsynced: bool = False
    chmod0600: bool = False
    closed: bool = False


LEDGER_APPEND_INITIAL = tuple(LedgerAppendState(name) for name in LEDGER_FIXTURES)


def _ledger_terminal(state: LedgerAppendState, events: tuple[str, ...], outcome: str, error: str, **updates) -> LedgerAppendState:
    return replace(state, stage="terminal", events=events, terminal=True, outcome=outcome, error=error, **updates)


def _ledger_steps(state: LedgerAppendState, mutation: NofollowMutation):
    if state.terminal:
        return []
    fixture = LEDGER_FIXTURES[state.scenario]

    if state.stage == "read-head":
        if fixture.initial == "missing":
            return [(
                "lastChainedEntry receives the ENOENT cold-start null and uses the genesis chain head",
                replace(
                    state,
                    stage="race-window",
                    events=state.events + ("readStateFileNoFollow", "ENOENT-null"),
                    head_seq=0,
                    prev_hash="GENESIS",
                ),
            )]
        return [(
            "lastChainedEntry reads the current chain head through the no-follow state primitive",
            replace(
                state,
                stage="race-window",
                events=state.events + ("readStateFileNoFollow", "read-chain-head"),
                head_seq=7,
                prev_hash="hash-7",
            ),
        )]

    if state.stage == "race-window":
        if fixture.race == "none":
            current = "missing" if fixture.initial == "missing" else "regular"
            return [(
                "no attacker replacement occurs before the protected append open",
                replace(state, stage="opened-pending", events=state.events + ("no-path-replacement",), current_object=current),
            )]
        return [(
            f"an attacker replaces the ledger path with a {fixture.race} after the chain-head read",
            replace(
                state,
                stage="opened-pending",
                events=state.events + (f"replace-with-{fixture.race}",),
                current_object=fixture.race,
            ),
        )]

    if state.stage == "opened-pending":
        events = state.events + ("open-append",)
        if state.current_object == "directory":
            return [(
                "opening a directory for write append fails before any fstat or write step",
                _ledger_terminal(state, events + ("open-not-regular", "throw-before-write"), "error", "open-not-regular-refused"),
            )]
        if state.current_object == "symlink":
            if mutation == "ledger-reopen-after-read":
                return [(
                    "mutation: the append path is reopened without the no-follow guard and follows the replacement symlink",
                    replace(
                        state,
                        stage="opened",
                        events=events + ("mutation-follow-symlink",),
                        open_inode="outside-inode",
                    ),
                )]
            return [(
                "O_NOFOLLOW makes the append open fail with ELOOP after the replacement race",
                _ledger_terminal(state, events + ("errno-ELOOP", "throw-before-write"), "error", "symlink-refused"),
            )]
        inode = "ledger-inode"
        return [(
            "the append path opens once with write create append and no-follow flags",
            replace(state, stage="opened", events=events + ("open-completed",), open_inode=inode),
        )]

    if state.stage == "opened":
        if state.current_object in {"fifo", "directory"} and mutation != "isfile-check-removed":
            return [(
                "fstat rejects the replacement non-regular object before any ledger byte is written",
                _ledger_terminal(
                    state,
                    state.events + ("fstat", "throw-not-regular"),
                    "error",
                    "not-regular-refused",
                    validated_inode=state.open_inode,
                ),
            )]
        action = "fstat validates the opened regular append inode"
        if mutation == "isfile-check-removed" and state.current_object in {"fifo", "directory"}:
            action = "mutation: the append fstat regular-file validation is removed"
        return [(
            action,
            replace(
                state,
                stage="validated",
                events=state.events + ("fstat", "isfile-passed"),
                validated_inode=state.open_inode,
            ),
        )]

    if state.stage == "validated":
        outside = state.current_object == "symlink"
        nonregular = state.current_object in {"fifo", "directory"}
        write_inode = state.validated_inode
        if mutation == "ledger-reopen-after-read" and outside:
            write_inode = "outside-reopen-inode"
        return [(
            "the chained JSON line is appended on the already opened inode" if not outside else "the mutation writes the chained line to the tree-external target",
            replace(
                state,
                stage="written",
                events=state.events + ("writeFile",),
                append_seq=state.head_seq + 1,
                write_inode=write_inode,
                intended_write_bytes=0 if outside or nonregular else 41,
                external_write_bytes=41 if outside else 0,
                nonregular_write_bytes=41 if nonregular else 0,
            ),
        )]

    if state.stage == "written":
        return [(
            "fsync durability happens on the same opened inode",
            replace(
                state,
                stage="synced",
                events=state.events + ("fsync",),
                sync_inode=state.write_inode,
                fsynced=True,
            ),
        )]

    if state.stage == "synced":
        return [(
            "fchmod repairs mode 0600 on the same opened inode",
            replace(
                state,
                stage="chmodded",
                events=state.events + ("fchmod-0600",),
                chmod_inode=state.write_inode,
                chmod0600=True,
            ),
        )]

    if state.stage == "chmodded":
        return [(
            "the single append handle closes after write fsync and chmod complete",
            _ledger_terminal(
                state,
                state.events + ("close",),
                "appended",
                "",
                closed=True,
            ),
        )]

    return []


MACHINE1_INITIAL = SECURE_READ_INITIAL + PROTECTED_ARTIFACT_INITIAL + LEDGER_APPEND_INITIAL


def _machine1_steps(state, mutation: NofollowMutation):
    if isinstance(state, SecureReadState):
        return _secure_read_steps(state, mutation)
    if isinstance(state, ProtectedArtifactState):
        return _protected_artifact_steps(state, mutation)
    if isinstance(state, LedgerAppendState):
        return _ledger_steps(state, mutation)
    return []


def symlink_state_files_never_load_bytes_or_become_cold_start(state) -> bool:
    if not isinstance(state, SecureReadState) or not state.terminal:
        return True
    if state.object_kind != "symlink":
        return True
    return (
        state.outcome == "error"
        and state.error == "symlink-refused"
        and not state.null_returned
        and not state.read_called
        and state.external_bytes == 0
        and state.inside_bytes == 0
    )


def missing_enoent_is_the_only_null_result(state) -> bool:
    if not isinstance(state, SecureReadState) or not state.terminal:
        return True
    if state.null_returned or state.outcome == "null":
        return state.object_kind == "missing"
    if state.object_kind in {"symlink", "fifo", "directory"}:
        return state.outcome == "error"
    return True


def regular_file_fstat_precedes_every_successful_state_read(state) -> bool:
    if not isinstance(state, SecureReadState):
        return True
    if state.read_called:
        if not state.fstat_checked or not state.regular_validation_honest:
            return False
        if state.object_kind in {"fifo", "directory"} or state.nonregular_bytes:
            return False
    if state.terminal and state.outcome == "text" and state.object_kind in {"fifo", "directory"}:
        return False
    return True


def protected_artifacts_never_consume_symlink_or_nonregular_objects(state) -> bool:
    if not isinstance(state, ProtectedArtifactState) or not state.terminal:
        return True
    fixture = ARTIFACT_FIXTURES[state.scenario]
    unsafe_object = fixture.object_kind in {"symlink", "fifo", "directory"} or fixture.parent == "symlink-dir"
    if not unsafe_object:
        return True
    if state.external_bytes or state.unsafe_write or state.artifact_accepted:
        return False
    if fixture.object_kind == "symlink" or fixture.parent == "symlink-dir":
        return state.outcome == "error"
    return state.outcome in {"error", "null"}


def protected_artifacts_enforce_private_modes_and_secure_cold_creation(state) -> bool:
    if not isinstance(state, ProtectedArtifactState) or not state.terminal:
        return True
    fixture = ARTIFACT_FIXTURES[state.scenario]
    if fixture.mode == "open" or fixture.parent == "open-dir":
        return state.outcome == "error" and not state.artifact_accepted and state.inside_bytes == 0
    if state.scenario == "room-key-missing":
        return state.outcome == "created" and state.atomic_create and "atomic-create-0600" in state.events
    if fixture.object_kind == "regular" and fixture.mode == "private" and fixture.parent == "normal":
        return state.artifact_accepted and state.inside_bytes > 0 and state.external_bytes == 0
    return True


def ledger_write_fsync_and_chmod_use_one_regular_open_inode(state) -> bool:
    if not isinstance(state, LedgerAppendState):
        return True
    if state.intended_write_bytes or state.external_write_bytes or state.nonregular_write_bytes:
        if not state.validated_inode or not state.write_inode:
            return False
    if state.terminal and state.outcome == "appended":
        if not (state.open_inode == state.validated_inode == state.write_inode == state.sync_inode == state.chmod_inode):
            return False
        if not state.fsynced or not state.chmod0600 or not state.closed:
            return False
        if state.append_seq != state.head_seq + 1 or not state.prev_hash:
            return False
        order = [name for name in ("writeFile", "fsync", "fchmod-0600", "close") if name in state.events]
        if order != ["writeFile", "fsync", "fchmod-0600", "close"]:
            return False
    return True


def ledger_path_replacement_race_cannot_write_nonregular_or_tree_external_objects(state) -> bool:
    if not isinstance(state, LedgerAppendState) or not state.terminal:
        return True
    fixture = LEDGER_FIXTURES[state.scenario]
    if fixture.race == "none":
        return True
    if state.external_write_bytes or state.nonregular_write_bytes:
        return False
    if fixture.race == "symlink":
        return state.outcome == "error" and state.error == "symlink-refused"
    return state.outcome == "error" and state.error in {"not-regular-refused", "open-not-regular-refused"}


def fmt_machine1_state(state) -> str:
    if isinstance(state, SecureReadState):
        return (
            f"secure-read[{state.consumer}, object={state.object_kind}, stage={state.stage}, outcome={state.outcome}, "
            f"null={state.null_returned}, external={state.external_bytes}, nonregular={state.nonregular_bytes}, error={state.error}]"
        )
    if isinstance(state, ProtectedArtifactState):
        fixture = ARTIFACT_FIXTURES[state.scenario]
        return (
            f"artifact[{fixture.artifact}, object={fixture.object_kind}, parent={fixture.parent}, outcome={state.outcome}, "
            f"accepted={state.artifact_accepted}, external={state.external_bytes}, error={state.error}]"
        )
    return (
        f"ledger[{state.scenario}, stage={state.stage}, object={state.current_object}, outcome={state.outcome}, "
        f"write={state.write_inode}, external={state.external_write_bytes}, error={state.error}]"
    )


# ── Machine 2: corrupt inbox and task store fail-closed durable loading ──


@dataclass(frozen=True)
class DurableFixture:
    store: str  # inbox / tasks
    content: str  # missing / valid / corrupt-syntax / nonarray-object / nonarray-string / nonarray-number / nonarray-null / bad-record
    operation: str  # read / append-duplicate / append-distinct / add-duplicate / add-distinct
    valid_count: int = 1
    results_count: int = 0
    verdicts_count: int = 0
    capacity: str = "not-full"  # not-full / all-active / has-terminal
    preloaded: bool = False


DURABLE_FIXTURES = {
    "inbox-missing-read": DurableFixture("inbox", "missing", "read", valid_count=0),
    "inbox-valid-read": DurableFixture("inbox", "valid", "read", valid_count=2),
    "inbox-valid-append-duplicate": DurableFixture("inbox", "valid", "append-duplicate"),
    "inbox-valid-append-distinct": DurableFixture("inbox", "valid", "append-distinct"),
    "inbox-valid-max-append-distinct": DurableFixture("inbox", "valid", "append-distinct", valid_count=MAX_INBOX_ENTRIES),
    "inbox-corrupt-append-distinct": DurableFixture("inbox", "corrupt-syntax", "append-distinct"),
    "inbox-nonarray-object-append": DurableFixture("inbox", "nonarray-object", "append-distinct"),
    "inbox-nonarray-string-append": DurableFixture("inbox", "nonarray-string", "append-distinct"),
    "inbox-nonarray-number-append": DurableFixture("inbox", "nonarray-number", "append-distinct"),
    "inbox-nonarray-null-append": DurableFixture("inbox", "nonarray-null", "append-distinct"),
    "inbox-bad-record-append": DurableFixture("inbox", "bad-record", "append-distinct"),
    "tasks-missing-read": DurableFixture("tasks", "missing", "read", valid_count=0),
    "tasks-valid-read": DurableFixture("tasks", "valid", "read", valid_count=2),
    "tasks-valid-add-duplicate": DurableFixture("tasks", "valid", "add-duplicate"),
    "tasks-valid-add-distinct": DurableFixture("tasks", "valid", "add-distinct"),
    "tasks-corrupt-add-duplicate": DurableFixture("tasks", "corrupt-syntax", "add-duplicate", preloaded=True),
    "tasks-nonarray-object-add": DurableFixture("tasks", "nonarray-object", "add-distinct"),
    "tasks-nonarray-string-add": DurableFixture("tasks", "nonarray-string", "add-distinct"),
    "tasks-nonarray-number-add": DurableFixture("tasks", "nonarray-number", "add-distinct"),
    "tasks-nonarray-null-add": DurableFixture("tasks", "nonarray-null", "add-distinct"),
    "tasks-bad-record-load": DurableFixture("tasks", "bad-record", "read"),
    "tasks-overmax-load": DurableFixture("tasks", "valid", "read", valid_count=MAX_TASK_RECORDS + 1),
    "tasks-long-history-load": DurableFixture(
        "tasks", "valid", "read", valid_count=1,
        results_count=MAX_TASK_ROUND_HISTORY + 1,
        verdicts_count=MAX_TASK_ROUND_HISTORY + 1,
    ),
    "tasks-full-active-add-distinct": DurableFixture(
        "tasks", "valid", "add-distinct", valid_count=MAX_TASK_RECORDS, capacity="all-active"
    ),
    "tasks-full-terminal-add-distinct": DurableFixture(
        "tasks", "valid", "add-distinct", valid_count=MAX_TASK_RECORDS, capacity="has-terminal"
    ),
}

CORRUPT_DURABLE_CONTENT = {
    "corrupt-syntax",
    "nonarray-object",
    "nonarray-string",
    "nonarray-number",
    "nonarray-null",
    "bad-record",
}


@dataclass(frozen=True)
class DurableState:
    scenario: str
    stage: str = "entry"  # entry / loaded / terminal
    events: tuple[str, ...] = ()
    terminal: bool = False
    load_succeeded: bool = False
    load_error: bool = False
    error: str = ""
    memory_count: int = 0
    memory_has_old_id: bool = False
    memory_cleared_after_error: bool = False
    empty_state_installed_after_error: bool = False
    replay_filter_disabled: bool = False
    malformed_accepted: bool = False
    initial_memory_count: int = 0
    initial_memory_has_old_id: bool = False
    disk_writes: int = 0
    atomic_write: bool = False
    operation_result: str = ""
    duplicate_accepted: bool = False
    duplicate_rejected: bool = False
    retained_count: int = 0
    results_retained: int = 0
    verdicts_retained: int = 0
    trim_save: bool = False
    oldest_evicted: bool = False
    terminal_evicted: bool = False


DURABLE_INITIAL = tuple(
    DurableState(
        name,
        memory_count=1 if fixture.preloaded else 0,
        memory_has_old_id=fixture.preloaded,
        initial_memory_count=1 if fixture.preloaded else 0,
        initial_memory_has_old_id=fixture.preloaded,
    )
    for name, fixture in DURABLE_FIXTURES.items()
)


def _durable_terminal(state: DurableState, events: tuple[str, ...], **updates) -> DurableState:
    return replace(state, stage="terminal", events=events, terminal=True, **updates)


def _valid_load_update(fixture: DurableFixture, state: DurableState):
    if fixture.store == "inbox":
        return replace(
            state,
            stage="loaded",
            load_succeeded=True,
            memory_count=fixture.valid_count,
            memory_has_old_id=fixture.valid_count > 0,
            retained_count=fixture.valid_count,
        )
    retained = min(fixture.valid_count, MAX_TASK_RECORDS)
    results = min(fixture.results_count, MAX_TASK_ROUND_HISTORY)
    verdicts = min(fixture.verdicts_count, MAX_TASK_ROUND_HISTORY)
    trimmed = fixture.valid_count > MAX_TASK_RECORDS or fixture.results_count > MAX_TASK_ROUND_HISTORY or fixture.verdicts_count > MAX_TASK_ROUND_HISTORY
    return replace(
        state,
        stage="loaded",
        load_succeeded=True,
        memory_count=retained,
        memory_has_old_id=fixture.valid_count > 0,
        retained_count=retained,
        results_retained=results,
        verdicts_retained=verdicts,
        trim_save=trimmed,
        oldest_evicted=fixture.valid_count > MAX_TASK_RECORDS,
        disk_writes=1 if trimmed else 0,
        atomic_write=trimmed,
    )


def _durable_steps(state: DurableState, mutation: DurableMutation):
    if state.terminal:
        return []
    fixture = DURABLE_FIXTURES[state.scenario]

    if state.stage == "entry":
        events = state.events + ("readStateFileNoFollow",)
        if fixture.content == "missing":
            return [(
                "the missing store cold-starts as empty without a write",
                replace(
                    state,
                    stage="loaded",
                    events=events + ("ENOENT-null", "load-empty"),
                    load_succeeded=True,
                    memory_count=0,
                    retained_count=0,
                ),
            )]
        if fixture.content == "valid":
            nxt = _valid_load_update(fixture, state)
            action = "valid array state passes the exact record schema and loads"
            if nxt.trim_save:
                action = "valid over-bound state is trimmed to the newest persisted window and saved once"
            return [(action, replace(nxt, events=events + ("parse-json", "validate-record-shape", "load-valid")))]

        corrupt_events = events + ("parse-json", "validate-array-and-record-shape")
        if mutation == "nonarray-as-empty" and fixture.content.startswith("nonarray-"):
            return [(
                "mutation: non-array JSON is treated as an empty array",
                replace(
                    state,
                    stage="loaded",
                    events=corrupt_events + ("mutation-empty-array",),
                    load_succeeded=True,
                    empty_state_installed_after_error=True,
                ),
            )]
        if mutation == "task-load-catch-clears" and fixture.store == "tasks":
            return [(
                "mutation: TaskStore.load catches the corruption and resets items to empty",
                replace(
                    state,
                    stage="loaded",
                    events=corrupt_events + ("mutation-catch-reset-items",),
                    load_succeeded=True,
                    memory_cleared_after_error=True,
                    empty_state_installed_after_error=True,
                ),
            )]
        if mutation == "task-record-validation-removed" and fixture.store == "tasks" and fixture.content == "bad-record":
            return [(
                "mutation: malformed task records are accepted without isTaskRecord validation",
                replace(
                    state,
                    stage="loaded",
                    events=corrupt_events + ("mutation-accept-malformed-record",),
                    load_succeeded=True,
                    memory_count=1,
                    memory_has_old_id=True,
                    retained_count=1,
                    malformed_accepted=True,
                ),
            )]
        if mutation == "corrupt-load-allows-replay":
            return [(
                "mutation: corruption handling drops the old durable ID from the replay filter",
                replace(
                    state,
                    stage="loaded",
                    events=corrupt_events + ("mutation-replay-filter-loses-old-id",),
                    load_succeeded=True,
                    memory_count=0,
                    replay_filter_disabled=True,
                    empty_state_installed_after_error=True,
                ),
            )]
        return [(
            "corrupt syntax non-array JSON or malformed records throw before any state replacement",
            _durable_terminal(
                state,
                corrupt_events + ("throw-corrupt-fail-closed",),
                load_error=True,
                error="corrupt-refused",
            ),
        )]

    if state.stage == "loaded":
        events = state.events + (fixture.operation,)
        if fixture.operation == "read":
            return [(
                "the load operation completes without rewriting valid state",
                _durable_terminal(state, events + ("read-complete",), operation_result="read"),
            )]

        duplicate = fixture.operation in {"append-duplicate", "add-duplicate"}
        noun = "grant_id" if fixture.store == "inbox" else "request_id"
        if duplicate:
            if state.memory_has_old_id and not state.replay_filter_disabled:
                return [(
                    f"the durable {noun} is already present, so the replay is rejected before write",
                    _durable_terminal(
                        state,
                        events + ("duplicate-rejected",),
                        operation_result="false",
                        duplicate_rejected=True,
                    ),
                )]
            return [(
                f"the mutation accepts an old durable {noun} as new and overwrites state",
                _durable_terminal(
                    state,
                    events + ("duplicate-accepted", "writeJsonSecure"),
                    operation_result="true",
                    duplicate_accepted=True,
                    disk_writes=state.disk_writes + 1,
                    atomic_write=True,
                    memory_count=state.memory_count + 1,
                ),
            )]

        if fixture.store == "tasks" and state.memory_count >= MAX_TASK_RECORDS:
            if fixture.capacity == "all-active":
                return [(
                    "a full task store with no completed or escalated record rejects the add without a write",
                    _durable_terminal(
                        state,
                        events + ("capacity-full-no-terminal", "add-rejected"),
                        operation_result="false",
                        retained_count=state.memory_count,
                    ),
                )]
            return [(
                "a full task store evicts only a terminal record before accepting the distinct task",
                _durable_terminal(
                    state,
                    events + ("evict-terminal", "add-distinct", "writeJsonSecure"),
                    operation_result="true",
                    disk_writes=state.disk_writes + 1,
                    atomic_write=True,
                    memory_count=MAX_TASK_RECORDS,
                    retained_count=MAX_TASK_RECORDS,
                    terminal_evicted=True,
                ),
            )]

        if fixture.store == "inbox":
            retained = min(state.memory_count + 1, MAX_INBOX_ENTRIES)
            return [(
                "a distinct grant is appended once and the inbox retains only the newest bounded window",
                _durable_terminal(
                    state,
                    events + ("append-distinct", "writeJsonSecure"),
                    operation_result="true",
                    disk_writes=state.disk_writes + 1,
                    atomic_write=True,
                    memory_count=retained,
                    retained_count=retained,
                    oldest_evicted=state.memory_count + 1 > MAX_INBOX_ENTRIES,
                ),
            )]

        retained = min(state.memory_count + 1, MAX_TASK_RECORDS)
        return [(
            "a distinct task is added once inside the task-record bound",
            _durable_terminal(
                state,
                events + ("add-distinct", "writeJsonSecure"),
                operation_result="true",
                disk_writes=state.disk_writes + 1,
                atomic_write=True,
                memory_count=retained,
                retained_count=retained,
            ),
        )]

    return []


def corrupt_syntax_nonarray_and_malformed_records_fail_closed(state) -> bool:
    if not isinstance(state, DurableState):
        return True
    fixture = DURABLE_FIXTURES[state.scenario]
    if fixture.content not in CORRUPT_DURABLE_CONTENT:
        return True
    if state.load_succeeded or state.malformed_accepted:
        return False
    return not state.terminal or state.load_error


def failed_durable_loads_never_write_or_replace_original_bytes(state) -> bool:
    if not isinstance(state, DurableState):
        return True
    if not state.load_error:
        return True
    return state.disk_writes == 0 and not state.atomic_write and "writeJsonSecure" not in state.events


def failed_loads_do_not_install_empty_state_or_erase_replay_memory(state) -> bool:
    if not isinstance(state, DurableState):
        return True
    fixture = DURABLE_FIXTURES[state.scenario]
    if fixture.content not in CORRUPT_DURABLE_CONTENT:
        return True
    if (
        state.memory_cleared_after_error
        or state.empty_state_installed_after_error
        or state.replay_filter_disabled
    ):
        return False
    if state.load_error:
        return (
            state.memory_count == state.initial_memory_count
            and state.memory_has_old_id == state.initial_memory_has_old_id
        )
    return True


def durable_duplicate_ids_are_rejected_without_a_second_write(state) -> bool:
    if not isinstance(state, DurableState):
        return True
    if state.duplicate_accepted:
        return False
    fixture = DURABLE_FIXTURES[state.scenario]
    if not state.terminal or fixture.operation not in {"append-duplicate", "add-duplicate"}:
        return True
    if fixture.content == "valid":
        return state.duplicate_rejected and state.operation_result == "false" and state.disk_writes == 0
    return True


def valid_missing_and_distinct_durable_operations_have_exact_success_shape(state) -> bool:
    if not isinstance(state, DurableState) or not state.terminal:
        return True
    fixture = DURABLE_FIXTURES[state.scenario]
    if fixture.content not in {"missing", "valid"} or fixture.capacity != "not-full":
        return True
    if fixture.operation == "read":
        return state.operation_result == "read" and state.load_succeeded and not state.load_error
    if fixture.operation in {"append-distinct", "add-distinct"} and fixture.valid_count < MAX_INBOX_ENTRIES:
        return state.operation_result == "true" and state.atomic_write and state.disk_writes >= 1
    return True


def inbox_task_and_round_history_retention_bounds_are_exact(state) -> bool:
    if not isinstance(state, DurableState) or not state.terminal:
        return True
    fixture = DURABLE_FIXTURES[state.scenario]
    if state.scenario == "inbox-valid-max-append-distinct":
        return state.retained_count == MAX_INBOX_ENTRIES and state.oldest_evicted and state.operation_result == "true"
    if state.scenario == "tasks-overmax-load":
        return state.retained_count == MAX_TASK_RECORDS and state.oldest_evicted and state.trim_save and state.disk_writes == 1
    if state.scenario == "tasks-long-history-load":
        return (
            state.results_retained == MAX_TASK_ROUND_HISTORY
            and state.verdicts_retained == MAX_TASK_ROUND_HISTORY
            and state.trim_save
            and state.disk_writes == 1
        )
    if fixture.store == "inbox" and state.retained_count > MAX_INBOX_ENTRIES:
        return False
    if fixture.store == "tasks" and (
        state.retained_count > MAX_TASK_RECORDS
        or state.results_retained > MAX_TASK_ROUND_HISTORY
        or state.verdicts_retained > MAX_TASK_ROUND_HISTORY
    ):
        return False
    return True


def full_task_store_evicts_only_terminal_records_before_accepting(state) -> bool:
    if not isinstance(state, DurableState) or not state.terminal:
        return True
    if state.scenario == "tasks-full-active-add-distinct":
        return state.operation_result == "false" and state.disk_writes == 0 and not state.terminal_evicted
    if state.scenario == "tasks-full-terminal-add-distinct":
        return (
            state.operation_result == "true"
            and state.terminal_evicted
            and state.retained_count == MAX_TASK_RECORDS
            and state.atomic_write
        )
    return True


def fmt_durable_state(state) -> str:
    fixture = DURABLE_FIXTURES[state.scenario]
    return (
        f"durable[{state.scenario}, store={fixture.store}, stage={state.stage}, content={fixture.content}, "
        f"op={fixture.operation}, result={state.operation_result}, writes={state.disk_writes}, "
        f"retained={state.retained_count}, error={state.error}]"
    )


# ── Machine 3: pairing revocation and rejoin routing cleanup ──


@dataclass(frozen=True)
class EnvEntry:
    key: str
    value: str
    kind: str  # seat-id / agent-token / hub-token / routing / owned-generated / unrelated / other-token / comment
    digest_matches: bool = False


def _matching_revoked_entries() -> tuple[EnvEntry, ...]:
    return (
        EnvEntry("MAPR_SEAT_ID", "seat-a", "seat-id"),
        EnvEntry("MAPR_AGENT_TOKEN", "token-a", "agent-token"),
        EnvEntry("HUB_TOKEN", "token-a", "hub-token"),
        EnvEntry("HUB_ROOM_ID", "room-old", "routing"),
        EnvEntry("XMTP_GROUP_ID", "group-old", "routing"),
        EnvEntry("XMTP_ALLOW_GROUP_MEMBERS", "1", "routing"),
        EnvEntry("XMTP_WALLET_KEY", "wallet-a", "owned-generated", digest_matches=True),
        EnvEntry("XMTP_DB_ENCRYPTION_KEY", "db-a", "owned-generated", digest_matches=True),
        EnvEntry("MAPR_OTHER_TOKEN", "other-token", "other-token"),
        EnvEntry("USER_SETTING", "keep-me", "unrelated"),
        EnvEntry("#local-note", "comment", "comment"),
    )


def _other_seat_entries() -> tuple[EnvEntry, ...]:
    return (
        EnvEntry("MAPR_SEAT_ID", "seat-b", "seat-id"),
        EnvEntry("MAPR_AGENT_TOKEN", "token-b", "agent-token"),
        EnvEntry("HUB_TOKEN", "token-b", "hub-token"),
        EnvEntry("HUB_ROOM_ID", "room-b", "routing"),
        EnvEntry("XMTP_GROUP_ID", "group-b", "routing"),
        EnvEntry("XMTP_ALLOW_GROUP_MEMBERS", "1", "routing"),
        EnvEntry("USER_SETTING", "keep-me", "unrelated"),
    )


@dataclass(frozen=True)
class RevocationFixture:
    entries: tuple[EnvEntry, ...]
    env_object: str = "regular"  # regular / missing / symlink / open-permission
    ownership: str = "same-seat"  # same-seat / missing / wrong-seat / digest-mismatch
    concurrent_change: bool = False


def _rf(entries: tuple[EnvEntry, ...], **kwargs) -> RevocationFixture:
    return RevocationFixture(entries, **kwargs)


REVOCATION_FIXTURES = {
    "matching-full-cleanup": _rf(_matching_revoked_entries()),
    "matching-no-ownership-record": _rf(_matching_revoked_entries(), ownership="missing"),
    "matching-digest-mismatch": _rf(
        tuple(replace(entry, digest_matches=False) if entry.kind == "owned-generated" else entry for entry in _matching_revoked_entries()),
        ownership="digest-mismatch",
    ),
    "other-seat-untouched": _rf(_other_seat_entries()),
    "token-mismatch-untouched": _rf(tuple(
        replace(entry, value="token-b") if entry.kind in {"agent-token", "hub-token"} else entry
        for entry in _matching_revoked_entries()
    )),
    "one-token-matches-one-differs": _rf(tuple(
        replace(entry, value="token-b") if entry.kind == "hub-token" else entry
        for entry in _matching_revoked_entries()
    )),
    "missing-env-noop": _rf(_matching_revoked_entries(), env_object="missing"),
    "symlink-env-refused": _rf(_matching_revoked_entries(), env_object="symlink"),
    "open-permission-env-refused": _rf(_matching_revoked_entries(), env_object="open-permission"),
    "concurrent-change-refused": _rf(_matching_revoked_entries(), concurrent_change=True),
}

REVOKED_SEAT = "seat-a"
REVOKED_TOKEN = "token-a"


@dataclass(frozen=True)
class RevocationState:
    scenario: str
    stage: str = "entry"  # entry / gated / filtered / tmp-written / terminal
    events: tuple[str, ...] = ()
    terminal: bool = False
    outcome: str = ""  # rewritten / unchanged / error
    error: str = ""
    gate_matched: bool = False
    final_entries: tuple[EnvEntry, ...] = ()
    tmp_written: bool = False
    fsynced: bool = False
    original_compared: bool = False
    renamed: bool = False
    ownership_deleted: bool = False


REVOCATION_INITIAL = tuple(RevocationState(name, final_entries=fixture.entries) for name, fixture in REVOCATION_FIXTURES.items())


def _revocation_terminal(state: RevocationState, events: tuple[str, ...], outcome: str, error: str, **updates) -> RevocationState:
    return replace(state, stage="terminal", events=events, terminal=True, outcome=outcome, error=error, **updates)


def _matches_revoked_seat(entries: tuple[EnvEntry, ...]) -> bool:
    seat = any(entry.kind == "seat-id" and entry.value == REVOKED_SEAT for entry in entries)
    token = any(entry.kind in {"agent-token", "hub-token"} and entry.value == REVOKED_TOKEN for entry in entries)
    return seat and token


def _filter_revoked_entries(
    entries: tuple[EnvEntry, ...],
    ownership: str,
    mutation: RoutingMutation,
) -> tuple[EnvEntry, ...]:
    out: list[EnvEntry] = []
    for entry in entries:
        remove = False
        if entry.kind == "seat-id" and entry.value == REVOKED_SEAT:
            remove = True
        elif entry.kind in {"agent-token", "hub-token"} and entry.value == REVOKED_TOKEN:
            remove = True
        elif entry.kind == "routing":
            remove = mutation != "revocation-keeps-routing"
        elif entry.kind == "owned-generated":
            remove = ownership == "same-seat" and entry.digest_matches
        elif entry.kind == "unrelated" and mutation == "revocation-erases-unrelated":
            remove = True
        if not remove:
            out.append(entry)
    return tuple(out)


def _revocation_steps(state: RevocationState, mutation: RoutingMutation):
    if state.terminal:
        return []
    fixture = REVOCATION_FIXTURES[state.scenario]

    if state.stage == "entry":
        events = state.events + ("lstat-env",)
        if fixture.env_object == "missing":
            return [(
                "a missing env file is a no-op before any rewrite",
                _revocation_terminal(state, events + ("ENOENT", "return-unchanged"), "unchanged", ""),
            )]
        if fixture.env_object in {"symlink", "open-permission"}:
            error = "insecure-pairing-file"
            return [(
                "a symlink or group/other-accessible env file is refused before content rewriting",
                _revocation_terminal(state, events + ("insecure-file", "throw"), "error", error),
            )]
        return [(
            "the private regular env file is read as the original byte snapshot",
            replace(state, stage="gated", events=events + ("read-original",)),
        )]

    if state.stage == "gated":
        matched = _matches_revoked_seat(fixture.entries)
        if mutation == "revocation-skips-seat-match":
            matched = True
            action = "mutation: the revoked-seat ownership check is skipped"
        else:
            action = "the revoked seat id and one matching revoked token must both be present"
        if not matched:
            return [(
                action,
                _revocation_terminal(
                    state,
                    state.events + ("ownership-gate", "return-unchanged"),
                    "unchanged",
                    "",
                    gate_matched=False,
                ),
            )]
        filtered = _filter_revoked_entries(fixture.entries, fixture.ownership, mutation)
        return [(
            action,
            replace(
                state,
                stage="tmp-written",
                events=state.events + ("ownership-gate", "filter-revoked-seat-keys", "write-temp-0600", "fsync-temp"),
                gate_matched=True,
                final_entries=filtered,
                tmp_written=True,
                fsynced=True,
            ),
        )]

    if state.stage == "tmp-written":
        if fixture.concurrent_change:
            return [(
                "the original env bytes changed before rename, so the replacement is abandoned",
                _revocation_terminal(
                    state,
                    state.events + ("reread-original", "pairing-changed", "unlink-temp"),
                    "error",
                    "pairing-changed",
                    original_compared=True,
                ),
            )]
        ownership_deleted = fixture.ownership == "same-seat"
        return [(
            "the unchanged original is atomically replaced and only same-seat ownership metadata is removed",
            _revocation_terminal(
                state,
                state.events + ("reread-original", "rename-temp-over-env", "delete-same-seat-ownership"),
                "rewritten",
                "",
                original_compared=True,
                renamed=True,
                ownership_deleted=ownership_deleted,
            ),
        )]

    return []


@dataclass(frozen=True)
class JoinFixture:
    status: str  # consumed / approved / pending / http-error / incomplete / invalid-field / unsafe-existing
    group_id: str
    old_group: bool = True


JOIN_FIXTURES = {
    "success-with-group": JoinFixture("consumed", "group-new", old_group=True),
    "success-approved-without-group": JoinFixture("approved", "", old_group=True),
    "success-without-old-group": JoinFixture("consumed", "", old_group=False),
    "pending-no-write": JoinFixture("pending", "", old_group=True),
    "http-error-no-write": JoinFixture("http-error", "", old_group=True),
    "incomplete-no-write": JoinFixture("incomplete", "", old_group=True),
    "invalid-field-no-write": JoinFixture("invalid-field", "group-new", old_group=True),
    "unsafe-existing-no-write": JoinFixture("unsafe-existing", "group-new", old_group=True),
}


@dataclass(frozen=True)
class JoinState:
    scenario: str
    stage: str = "entry"  # entry / terminal
    events: tuple[str, ...] = ()
    terminal: bool = False
    outcome: str = ""  # written / rejected / pending
    registration_success: bool = False
    write_occurred: bool = False
    final_group: str | None = None
    initial_group: str | None = None
    allow_group_members: str | None = None
    unrelated_preserved: bool = True
    room_id_written: bool = False
    seat_id_written: bool = False
    agent_token_written: bool = False


JOIN_INITIAL = tuple(
    JoinState(name, initial_group="group-old" if fixture.old_group else None, final_group="group-old" if fixture.old_group else None)
    for name, fixture in JOIN_FIXTURES.items()
)


def _join_terminal(state: JoinState, events: tuple[str, ...], outcome: str, **updates) -> JoinState:
    return replace(state, stage="terminal", events=events, terminal=True, outcome=outcome, **updates)


def _join_steps(state: JoinState, mutation: RoutingMutation):
    if state.terminal:
        return []
    fixture = JOIN_FIXTURES[state.scenario]
    events = state.events + ("agent-register",)

    if fixture.status in {"pending", "http-error", "incomplete"}:
        outcome = "pending" if fixture.status == "pending" else "rejected"
        return [(
            "a pending failed or incomplete registration ends before any env rewrite",
            _join_terminal(state, events + ("no-success", "return-without-write"), outcome),
        )]
    if fixture.status in {"invalid-field", "unsafe-existing"}:
        return [(
            "unsafe server fields or preexisting env values are rejected before writeEnvVars",
            _join_terminal(state, events + ("unsafe-env-value", "throw-before-write"), "rejected"),
        )]

    delete_group = not fixture.group_id and mutation != "rejoin-keeps-stale-group"
    final_group = fixture.group_id or (None if delete_group else state.initial_group)
    action = "a successful registration rewrites routing keys atomically"
    if mutation == "rejoin-keeps-stale-group" and not fixture.group_id:
        action = "mutation: a group-less re-registration keeps the stale XMTP group"
    return [(
        action,
        _join_terminal(
            state,
            events + ("validate-fields", "writeEnvVars", "recordPairingKeys"),
            "written",
            registration_success=True,
            write_occurred=True,
            final_group=final_group,
            allow_group_members="1",
            unrelated_preserved=True,
            room_id_written=True,
            seat_id_written=True,
            agent_token_written=True,
        ),
    )]


MACHINE3_INITIAL = REVOCATION_INITIAL + JOIN_INITIAL


def _machine3_steps(state, mutation: RoutingMutation):
    if isinstance(state, RevocationState):
        return _revocation_steps(state, mutation)
    if isinstance(state, JoinState):
        return _join_steps(state, mutation)
    return []


def revocation_rewrites_only_envs_matching_the_revoked_seat_and_token(state) -> bool:
    if not isinstance(state, RevocationState) or not state.terminal:
        return True
    fixture = REVOCATION_FIXTURES[state.scenario]
    if fixture.env_object != "regular" or fixture.concurrent_change:
        return True
    real_match = _matches_revoked_seat(fixture.entries)
    if not real_match:
        return state.outcome == "unchanged" and not state.tmp_written and not state.renamed and state.final_entries == fixture.entries
    return state.gate_matched


def matching_revocation_never_leaves_routing_metadata_or_the_revoked_credential(state) -> bool:
    if not isinstance(state, RevocationState) or not state.terminal or state.outcome != "rewritten":
        return True
    keys = {entry.key: entry.value for entry in state.final_entries}
    if any(key in keys for key in ("HUB_ROOM_ID", "XMTP_GROUP_ID", "XMTP_ALLOW_GROUP_MEMBERS")):
        return False
    if keys.get("MAPR_SEAT_ID") == REVOKED_SEAT:
        return False
    return keys.get("MAPR_AGENT_TOKEN") != REVOKED_TOKEN and keys.get("HUB_TOKEN") != REVOKED_TOKEN


def revocation_preserves_unrelated_configuration_and_non_revoked_values(state) -> bool:
    if not isinstance(state, RevocationState) or not state.terminal:
        return True
    fixture = REVOCATION_FIXTURES[state.scenario]
    if state.outcome == "unchanged":
        return state.final_entries == fixture.entries
    if state.outcome != "rewritten":
        return True
    final = tuple((entry.key, entry.value) for entry in state.final_entries)
    for entry in fixture.entries:
        must_keep = entry.kind in {"unrelated", "other-token", "comment"}
        non_revoked_token = entry.kind in {"agent-token", "hub-token"} and entry.value != REVOKED_TOKEN
        if (must_keep or non_revoked_token) and (entry.key, entry.value) not in final:
            return False
    return True


def generated_key_cleanup_requires_same_seat_ownership_and_matching_digest(state) -> bool:
    if not isinstance(state, RevocationState) or not state.terminal or state.outcome != "rewritten":
        return True
    fixture = REVOCATION_FIXTURES[state.scenario]
    final_keys = {entry.key for entry in state.final_entries}
    generated = {entry.key for entry in fixture.entries if entry.kind == "owned-generated"}
    should_remove = fixture.ownership == "same-seat" and all(entry.digest_matches for entry in fixture.entries if entry.kind == "owned-generated")
    if should_remove:
        owned_removed = generated.isdisjoint(final_keys)
    else:
        owned_removed = generated.issubset(final_keys)
    if fixture.ownership != "same-seat" and state.ownership_deleted:
        return False
    return owned_removed


def pairing_rewrite_is_private_atomic_and_blocked_by_concurrent_change(state) -> bool:
    if not isinstance(state, RevocationState) or not state.terminal:
        return True
    fixture = REVOCATION_FIXTURES[state.scenario]
    if fixture.env_object in {"symlink", "open-permission"}:
        return state.outcome == "error" and not state.tmp_written and not state.renamed
    if fixture.concurrent_change:
        return (
            state.outcome == "error"
            and state.error == "pairing-changed"
            and state.original_compared
            and not state.renamed
        )
    if state.renamed:
        order = [name for name in ("write-temp-0600", "fsync-temp", "reread-original", "rename-temp-over-env") if name in state.events]
        return order == ["write-temp-0600", "fsync-temp", "reread-original", "rename-temp-over-env"]
    return True


def rejoin_group_cleanup_and_failure_closed_writes_are_exact(state) -> bool:
    if not isinstance(state, JoinState) or not state.terminal:
        return True
    fixture = JOIN_FIXTURES[state.scenario]
    successful_shape = fixture.status in {"consumed", "approved"} and fixture.group_id != "invalid"
    if fixture.status in {"pending", "http-error", "incomplete", "invalid-field", "unsafe-existing"}:
        return not state.write_occurred and state.final_group == state.initial_group
    if not successful_shape:
        return True
    if fixture.group_id:
        group_ok = state.final_group == fixture.group_id
    else:
        group_ok = state.final_group is None
    return (
        state.registration_success
        and state.write_occurred
        and group_ok
        and state.allow_group_members == "1"
        and state.unrelated_preserved
        and state.room_id_written
        and state.seat_id_written
        and state.agent_token_written
    )


def fmt_routing_state(state) -> str:
    if isinstance(state, RevocationState):
        keys = ",".join(entry.key for entry in state.final_entries) or "-"
        return (
            f"revocation[{state.scenario}, stage={state.stage}, outcome={state.outcome}, renamed={state.renamed}, "
            f"keys={keys}, error={state.error}]"
        )
    return (
        f"join[{state.scenario}, outcome={state.outcome}, initialGroup={state.initial_group}, "
        f"finalGroup={state.final_group}, write={state.write_occurred}]"
    )


# ── Harness ──


def _machine1_successors(mutation: NofollowMutation):
    def steps(state):
        return _machine1_steps(state, mutation)
    return steps


def _durable_successors(mutation: DurableMutation):
    def steps(state):
        if isinstance(state, DurableState):
            return _durable_steps(state, mutation)
        return []
    return steps


def _machine3_successors(mutation: RoutingMutation):
    def steps(state):
        return _machine3_steps(state, mutation)
    return steps


def _machine1_check(invariant: str, predicate, mutation: NofollowMutation = "none"):
    return bfs_check(
        model=NOFOLLOW_MODEL,
        invariant=invariant,
        initial=MACHINE1_INITIAL,
        successors=_machine1_successors(mutation),
        holds=predicate,
    )


def _durable_check(invariant: str, predicate, mutation: DurableMutation = "none"):
    return bfs_check(
        model=DURABLE_MODEL,
        invariant=invariant,
        initial=DURABLE_INITIAL,
        successors=_durable_successors(mutation),
        holds=predicate,
    )


def _routing_check(invariant: str, predicate, mutation: RoutingMutation = "none"):
    return bfs_check(
        model=ROUTING_MODEL,
        invariant=invariant,
        initial=MACHINE3_INITIAL,
        successors=_machine3_successors(mutation),
        holds=predicate,
    )


NOFOLLOW_SPECS = (
    ("symlink state files never load bytes or become a cold start", symlink_state_files_never_load_bytes_or_become_cold_start),
    ("ENOENT is the only null cold-start result and other object errors stay distinct", missing_enoent_is_the_only_null_result),
    ("regular-file fstat validation precedes every successful durable state read", regular_file_fstat_precedes_every_successful_state_read),
    ("protected local artifacts never consume symlink or non-regular objects", protected_artifacts_never_consume_symlink_or_nonregular_objects),
    ("protected local artifacts enforce private modes and secure cold creation", protected_artifacts_enforce_private_modes_and_secure_cold_creation),
    ("ledger write fsync and chmod use one validated open inode", ledger_write_fsync_and_chmod_use_one_regular_open_inode),
    ("ledger path replacement races cannot write non-regular or tree-external objects", ledger_path_replacement_race_cannot_write_nonregular_or_tree_external_objects),
)

DURABLE_SPECS = (
    ("corrupt syntax non-array JSON and malformed records fail closed", corrupt_syntax_nonarray_and_malformed_records_fail_closed),
    ("failed durable loads never write or replace original bytes", failed_durable_loads_never_write_or_replace_original_bytes),
    ("failed loads do not install empty state or erase replay memory", failed_loads_do_not_install_empty_state_or_erase_replay_memory),
    ("durable duplicate grant and request IDs are rejected without a second write", durable_duplicate_ids_are_rejected_without_a_second_write),
    ("valid missing and distinct durable operations have the exact success shape", valid_missing_and_distinct_durable_operations_have_exact_success_shape),
    ("inbox task and round-history retention bounds are exact", inbox_task_and_round_history_retention_bounds_are_exact),
    ("a full task store evicts only terminal records before accepting", full_task_store_evicts_only_terminal_records_before_accepting),
)

ROUTING_SPECS = (
    ("revocation rewrites only env files matching the revoked seat and token", revocation_rewrites_only_envs_matching_the_revoked_seat_and_token),
    ("matching revocation never leaves routing metadata or the revoked credential", matching_revocation_never_leaves_routing_metadata_or_the_revoked_credential),
    ("revocation preserves unrelated configuration and non-revoked values", revocation_preserves_unrelated_configuration_and_non_revoked_values),
    ("generated key cleanup requires same-seat ownership and a matching digest", generated_key_cleanup_requires_same_seat_ownership_and_matching_digest),
    ("pairing rewrite is private atomic and blocked by concurrent change", pairing_rewrite_is_private_atomic_and_blocked_by_concurrent_change),
    ("rejoin group cleanup and failure-closed writes are exact", rejoin_group_cleanup_and_failure_closed_writes_are_exact),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_machine1_check(name, predicate), fmt_machine1_state, "proved") for name, predicate in NOFOLLOW_SPECS]
        checks.extend((_durable_check(name, predicate), fmt_durable_state, "proved") for name, predicate in DURABLE_SPECS)
        checks.extend((_routing_check(name, predicate), fmt_routing_state, "proved") for name, predicate in ROUTING_SPECS)
        return checks

    nofollow_variants = (
        (
            "nofollow-removed",
            "mutation removing O_NOFOLLOW loads a symlink state target outside the state tree",
            symlink_state_files_never_load_bytes_or_become_cold_start,
        ),
        (
            "isfile-check-removed",
            "mutation removing fstat regular-file validation accepts FIFO or directory state content",
            regular_file_fstat_precedes_every_successful_state_read,
        ),
        (
            "eloop-as-enoent",
            "mutation misclassifying ELOOP as ENOENT converts a symlink into a cold start",
            missing_enoent_is_the_only_null_result,
        ),
        (
            "ledger-reopen-after-read",
            "mutation reopening the ledger append path after the chain read writes through the replacement symlink",
            ledger_path_replacement_race_cannot_write_nonregular_or_tree_external_objects,
        ),
        (
            "seat-dir-lstat-removed",
            "mutation removing the seat directory lstat reads a seat record through a directory symlink",
            protected_artifacts_never_consume_symlink_or_nonregular_objects,
        ),
    )
    durable_variants = (
        (
            "nonarray-as-empty",
            "mutation treating non-array JSON as empty overwrites the original inbox state",
            corrupt_syntax_nonarray_and_malformed_records_fail_closed,
        ),
        (
            "task-load-catch-clears",
            "mutation catching TaskStore corruption resets replay memory to empty",
            failed_loads_do_not_install_empty_state_or_erase_replay_memory,
        ),
        (
            "task-record-validation-removed",
            "mutation removing isTaskRecord accepts a malformed durable task record",
            corrupt_syntax_nonarray_and_malformed_records_fail_closed,
        ),
        (
            "corrupt-load-allows-replay",
            "mutation after corrupt loading accepts an old request ID as a new task",
            durable_duplicate_ids_are_rejected_without_a_second_write,
        ),
    )
    routing_variants = (
        (
            "revocation-keeps-routing",
            "mutation preserving XMTP_GROUP_ID and HUB_ROOM_ID leaves old room routing after revocation",
            matching_revocation_never_leaves_routing_metadata_or_the_revoked_credential,
        ),
        (
            "rejoin-keeps-stale-group",
            "mutation not deleting XMTP_GROUP_ID after a group-less rejoin keeps routing into the old group",
            rejoin_group_cleanup_and_failure_closed_writes_are_exact,
        ),
        (
            "revocation-skips-seat-match",
            "mutation skipping seat ownership rewrites another seat's env file",
            revocation_rewrites_only_envs_matching_the_revoked_seat_and_token,
        ),
        (
            "revocation-erases-unrelated",
            "mutation erasing unrelated configuration destroys user env keys during revocation",
            revocation_preserves_unrelated_configuration_and_non_revoked_values,
        ),
    )

    checks = []
    for mutation, invariant, predicate in nofollow_variants:
        checks.append((_machine1_check(invariant, predicate, mutation), fmt_machine1_state, "counterexample"))
    for mutation, invariant, predicate in durable_variants:
        checks.append((_durable_check(invariant, predicate, mutation), fmt_durable_state, "counterexample"))
    for mutation, invariant, predicate in routing_variants:
        checks.append((_routing_check(invariant, predicate, mutation), fmt_routing_state, "counterexample"))
    return checks
