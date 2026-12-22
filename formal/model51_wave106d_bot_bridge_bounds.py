"""Model 51 — Wave 106D bot-bridge private state, identity, and outbox bounds.

Grounding in Wave 106D (PR #328) on origin/main:

- ``workers/xmtp-member/src/bot-bridge.ts`` creates the bridge state directory
  with mode 0700, rejects symlink/non-directory state directories after
  ``lstat``, and repairs the real directory before any state use.
- ``identity.json`` and ``seat.json`` reads open with ``O_NOFOLLOW``, validate
  the already-opened object with ``fstat``, require a regular file with no
  group/other permission bits, and only then parse JSON.  Missing identity is
  created through ``writeTextSecureExclusive``; an ``EEXIST`` race rereads the
  winner instead of overwriting it.  Malformed existing identity is rejected.
- Outbox reads use the same no-follow/same-inode object boundary and keep the
  exact ``maxBytes``/``maxBytes + 1`` distinction.  ``.rejected`` artifacts are
  lifecycle-pruned to at most 64 by mtime then name; ordinary outbound files
  are outside that suffix lifecycle.

Finite scope: private keys, file bytes, and object contents are equality labels.
One concurrent identity creator is enough to cover the exclusive-create race.
Retention directory entries are symbolic names with exact mtimes; directory
mutation during the two-pass scan is outside this finite boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

STATE_DIR_MODEL = "wave106d-bot-bridge-private-state-directory-boundary"
STATE_READ_MODEL = "wave106d-bot-bridge-nofollow-private-state-read"
IDENTITY_MODEL = "wave106d-bot-identity-exclusive-create-race-boundary"
OUTBOX_OBJECT_MODEL = "wave106d-bot-outbox-nofollow-regular-bounded-read"
REJECTED_MODEL = "wave106d-bot-rejected-outbox-64-lifecycle-boundary"

StateDirMutation = Literal["none", "state-dir-symlink-followed"]
StateReadMutation = Literal["none", "state-read-follows-symlink", "state-read-skips-fstat-mode"]
IdentityMutation = Literal["none", "identity-overwrite-existing", "invalid-identity-overwritten"]
OutboxMutation = Literal["none", "outbox-follows-symlink", "outbox-skips-fstat"]
RejectedMutation = Literal["none", "retention-unbounded", "retention-deletes-ready"]

MAX_REJECTED = 64


# ── Machine 1: private bridge state directory ──


@dataclass(frozen=True)
class StateDirState:
    object_kind: str  # absent / real / symlink / file
    stage: str = "mkdir"  # mkdir / lstat / terminal
    terminal: bool = False
    success: bool = False
    chmod_0700: bool = False
    used_for_state: bool = False
    followed_symlink: bool = False
    events: tuple[str, ...] = ()


STATE_DIR_INITIAL = tuple(StateDirState(kind) for kind in ("absent", "real", "symlink", "file"))


def _state_dir_terminal(state: StateDirState, success: bool, events: tuple[str, ...], **updates) -> StateDirState:
    return replace(state, stage="terminal", terminal=True, success=success, events=events, **updates)


def _state_dir_steps(state: StateDirState, mutation: StateDirMutation) -> Iterable[tuple[str, StateDirState]]:
    if state.terminal:
        return
    if state.stage == "mkdir":
        yield "mkdir the bridge state directory with mode 0700 before inspecting the resulting path", replace(
            state,
            stage="lstat",
            events=state.events + ("mkdir-state-dir-0700",),
        )
        return
    if state.stage == "lstat":
        unsafe = state.object_kind in {"symlink", "file"}
        events = state.events + ("lstat-state-dir",)
        if unsafe and mutation != "state-dir-symlink-followed":
            yield "lstat rejects a symlink or non-directory before chmod or any identity/seat use", _state_dir_terminal(
                state,
                False,
                events + ("throw-unsafe-state-dir-before-chmod",),
            )
            return
        if unsafe:
            yield "mutation: the unsafe state directory is chmodded and used", _state_dir_terminal(
                state,
                True,
                events + ("mutation-type-check-skipped", "chmod-state-dir-0700", "use-state-dir"),
                chmod_0700=True,
                used_for_state=True,
                followed_symlink=state.object_kind == "symlink",
            )
            return
        yield "the real state directory is repaired to mode 0700 and only then used", _state_dir_terminal(
            state,
            True,
            events + ("chmod-state-dir-0700", "use-state-dir"),
            chmod_0700=True,
            used_for_state=True,
        )


def bridge_state_directory_is_real_private_and_symlinks_fail_before_chmod_or_use(state: StateDirState) -> bool:
    unsafe = state.object_kind in {"symlink", "file"}
    if unsafe and (state.chmod_0700 or state.used_for_state or state.followed_symlink or state.success):
        return False
    if not state.terminal or not state.success:
        return True
    return state.chmod_0700 and state.used_for_state


def fmt_state_dir(state: StateDirState) -> str:
    return f"statedir[{state.object_kind}/{state.stage}, chmod={state.chmod_0700}, used={state.used_for_state}, ok={state.success}]"


# ── Machine 2: no-follow private state reads ──


@dataclass(frozen=True)
class StateReadFixture:
    consumer: str  # identity.json / seat.json
    object_kind: str  # missing / regular-private / regular-open / symlink / fifo / directory


STATE_READ_CASES = {
    f"{consumer}-{kind}": StateReadFixture(consumer, kind)
    for consumer in ("identity.json", "seat.json")
    for kind in ("missing", "regular-private", "regular-open", "symlink", "fifo", "directory")
}


@dataclass(frozen=True)
class StateReadState:
    scenario: str
    stage: str = "open"  # open / fstat / terminal
    terminal: bool = False
    outcome: str = ""  # missing / object / error
    events: tuple[str, ...] = ()
    followed_symlink: bool = False
    fstat_checked: bool = False
    mode_checked: bool = False
    parsed_object: bool = False
    yielded_object: bool = False
    external_bytes_read: bool = False
    nonregular_read: bool = False


STATE_READ_INITIAL = tuple(StateReadState(case) for case in STATE_READ_CASES)


def _state_read_terminal(state: StateReadState, outcome: str, events: tuple[str, ...], **updates) -> StateReadState:
    return replace(state, stage="terminal", terminal=True, outcome=outcome, events=events, **updates)


def _state_read_steps(state: StateReadState, mutation: StateReadMutation) -> Iterable[tuple[str, StateReadState]]:
    if state.terminal:
        return
    fixture = STATE_READ_CASES[state.scenario]

    if state.stage == "open":
        events = state.events + ("open-O_RDONLY",)
        if fixture.object_kind == "missing":
            yield "ENOENT alone becomes the absent-state result", _state_read_terminal(
                state,
                "missing",
                events + ("errno-ENOENT", "return-undefined"),
            )
            return
        if fixture.object_kind == "symlink" and mutation != "state-read-follows-symlink":
            yield "O_NOFOLLOW makes a symlink fail with ELOOP rather than becoming an absent state", _state_read_terminal(
                state,
                "error",
                events + ("O_NOFOLLOW", "errno-ELOOP", "throw-state-error"),
            )
            return
        if fixture.object_kind == "symlink":
            yield "mutation: open follows the symlink to external bytes", replace(
                state,
                stage="fstat",
                events=events + ("mutation-open-follows-symlink",),
                followed_symlink=True,
            )
            return
        yield "open the state object without following a final symlink", replace(
            state,
            stage="fstat",
            events=events + ("O_NOFOLLOW", "open-completed"),
        )
        return

    if state.stage == "fstat":
        if mutation == "state-read-skips-fstat-mode":
            yield "mutation: fstat regular-file and permission validation are skipped before parsing", _state_read_terminal(
                state,
                "object",
                state.events + ("mutation-skip-fstat-and-mode", "readFile", "parse-json-object"),
                parsed_object=True,
                yielded_object=True,
                external_bytes_read=state.followed_symlink,
                nonregular_read=fixture.object_kind in {"fifo", "directory"},
            )
            return
        events = state.events + ("fstat-opened-handle",)
        if fixture.object_kind in {"fifo", "directory"}:
            yield "fstat rejects a non-regular opened object before readFile", _state_read_terminal(
                state,
                "error",
                events + ("not-regular", "throw-before-readFile"),
                fstat_checked=True,
            )
            return
        if fixture.object_kind == "regular-open":
            yield "fstat mode validation rejects group/other permission bits before readFile", _state_read_terminal(
                state,
                "error",
                events + ("mode-has-group-or-other-bits", "throw-before-readFile"),
                fstat_checked=True,
                mode_checked=True,
            )
            return
        yield "fstat accepts the same opened regular private file and only then parses JSON", _state_read_terminal(
            state,
            "object",
            events + ("regular-file", "mode-0600-or-stricter", "readFile", "parse-json-object"),
            fstat_checked=True,
            mode_checked=True,
            parsed_object=True,
            yielded_object=True,
            external_bytes_read=state.followed_symlink,
        )


def bridge_state_reads_use_nofollow_fstat_and_private_mode_before_parsing(state: StateReadState) -> bool:
    if state.followed_symlink or state.external_bytes_read or state.nonregular_read:
        return False
    if not state.terminal or state.outcome != "object":
        return True
    if not (state.fstat_checked and state.mode_checked and state.parsed_object):
        return False
    events = state.events
    return events.index("fstat-opened-handle") < events.index("readFile") < events.index("parse-json-object")


def bridge_state_reads_fail_closed_for_symlink_nonregular_or_overpermission_objects(state: StateReadState) -> bool:
    fixture = STATE_READ_CASES[state.scenario]
    unsafe = fixture.object_kind in {"symlink", "fifo", "directory", "regular-open"}
    if not unsafe:
        return True
    return not state.yielded_object and state.outcome != "object"


def fmt_state_read(state: StateReadState) -> str:
    fixture = STATE_READ_CASES[state.scenario]
    return (
        f"stateread[{fixture.consumer}/{fixture.object_kind}, out={state.outcome or state.stage}, "
        f"fstat={state.fstat_checked}, mode={state.mode_checked}, ext={state.external_bytes_read}]"
    )


# ── Machine 3: identity load-or-create exclusive race ──


@dataclass(frozen=True)
class IdentityState:
    scenario: str  # existing-valid / existing-invalid / missing-no-race / missing-race
    stage: str = "read"  # read / decide / write / reread / terminal
    terminal: bool = False
    success: bool = False
    durable_identity: str = ""
    memory_identity: str = ""
    write_attempts: int = 0
    overwrite_existing: bool = False
    invalid_rejected: bool = False
    winner_reread: bool = False
    exclusive_link: bool = False
    temp_0600_fsynced: bool = False
    events: tuple[str, ...] = ()


IDENTITY_INITIAL = tuple(IdentityState(case) for case in ("existing-valid", "existing-invalid", "missing-no-race", "missing-race"))


def _identity_terminal(state: IdentityState, success: bool, events: tuple[str, ...], **updates) -> IdentityState:
    return replace(state, stage="terminal", terminal=True, success=success, events=events, **updates)


def _identity_steps(state: IdentityState, mutation: IdentityMutation) -> Iterable[tuple[str, IdentityState]]:
    if state.terminal:
        return

    if state.stage == "read":
        if state.scenario == "existing-valid":
            yield "read and validate both private key shapes in the existing identity", replace(
                state,
                stage="terminal",
                terminal=True,
                success=True,
                durable_identity="existing",
                memory_identity="existing",
                events=state.events + ("readState-private-existing", "valid-private-key-shapes", "reuse-existing-without-write"),
            )
            return
        if state.scenario == "existing-invalid":
            if mutation == "invalid-identity-overwritten":
                yield "mutation: a malformed identity is overwritten instead of rejected", _identity_terminal(
                    state,
                    True,
                    state.events + ("mutation-invalid-overwritten", "write-unvalidated-identity"),
                    durable_identity="replacement",
                    memory_identity="replacement",
                    write_attempts=1,
                    overwrite_existing=True,
                )
                return
            yield "a malformed existing identity is rejected and left intact", _identity_terminal(
                state,
                False,
                state.events + ("readState-private-existing", "invalid-private-key-shape", "throw-without-write"),
                durable_identity="invalid-existing",
                invalid_rejected=True,
            )
            return
        yield "a missing identity generates fresh random key material only in memory", replace(
            state,
            stage="write",
            memory_identity="candidate",
            events=state.events + ("readState-ENOENT", "generate-two-private-keys"),
        )
        return

    if state.stage == "write":
        raced = state.scenario == "missing-race"
        events = state.events + ("serialize-identity", "open-temp-wx-0600", "write-file", "fsync-temp", "close-temp")
        if raced:
            events += ("concurrent-creator-wins-exclusive-link",)
        if mutation == "identity-overwrite-existing" and raced:
            yield "mutation: the losing creator overwrites the winner instead of treating EEXIST as a reread boundary", _identity_terminal(
                state,
                True,
                events + ("mutation-nonexclusive-overwrite", "use-candidate"),
                durable_identity="candidate",
                memory_identity="candidate",
                write_attempts=2,
                overwrite_existing=True,
                temp_0600_fsynced=True,
            )
            return
        durable = "winner" if raced else "candidate"
        memory = durable
        yield "exclusively link the fsynced 0600 identity and make an EEXIST loser reread the winner", _identity_terminal(
            state,
            True,
            events + ("exclusive-link-or-EEXIST", "reread-winner-after-EEXIST" if raced else "durable-identity-installed", "use-durable-identity"),
            durable_identity=durable,
            memory_identity=memory,
            write_attempts=2 if raced else 1,
            winner_reread=raced,
            exclusive_link=True,
            temp_0600_fsynced=True,
        )


def existing_identity_is_reused_or_rejected_never_silently_overwritten(state: IdentityState) -> bool:
    if state.scenario == "existing-valid":
        return state.write_attempts == 0 and (not state.terminal or state.memory_identity == "existing")
    if state.scenario == "existing-invalid":
        if state.overwrite_existing or state.write_attempts:
            return False
        return not state.terminal or (not state.success and state.invalid_rejected and state.durable_identity == "invalid-existing")
    return True


def identity_creation_is_secure_exclusive_and_racy_creators_converge_to_the_durable_winner(state: IdentityState) -> bool:
    if state.overwrite_existing:
        return False
    if not state.terminal or not state.success or state.scenario.startswith("existing"):
        return True
    if not (state.temp_0600_fsynced and state.exclusive_link):
        return False
    if state.memory_identity != state.durable_identity:
        return False
    if state.scenario == "missing-race":
        return state.durable_identity == "winner" and state.winner_reread
    return state.durable_identity == "candidate"


def fmt_identity(state: IdentityState) -> str:
    return (
        f"identity[{state.scenario}/{state.stage}, durable={state.durable_identity or '-'}, memory={state.memory_identity or '-'}, "
        f"writes={state.write_attempts}, overwrite={state.overwrite_existing}]"
    )


# ── Machine 4: outbox object type and exact byte boundary ──


@dataclass(frozen=True)
class OutboxFixture:
    object_kind: str  # regular / symlink / fifo
    size: str  # under / exact / over


OUTBOX_CASES = {
    "regular-under": OutboxFixture("regular", "under"),
    "regular-exact": OutboxFixture("regular", "exact"),
    "regular-over": OutboxFixture("regular", "over"),
    "symlink-exact": OutboxFixture("symlink", "exact"),
    "fifo-under": OutboxFixture("fifo", "under"),
}


@dataclass(frozen=True)
class OutboxState:
    scenario: str
    stage: str = "open"  # open / fstat / terminal
    terminal: bool = False
    outcome: str = ""  # ok / too_large / error
    events: tuple[str, ...] = ()
    followed_symlink: bool = False
    external_text_sent: bool = False
    nonregular_read: bool = False
    fstat_checked: bool = False
    read_bytes: int = 0
    max_bytes: int = 8
    truncated_accepted: bool = False


OUTBOX_INITIAL = tuple(OutboxState(case) for case in OUTBOX_CASES)


def _outbox_terminal(state: OutboxState, outcome: str, events: tuple[str, ...], **updates) -> OutboxState:
    return replace(state, stage="terminal", terminal=True, outcome=outcome, events=events, **updates)


def _outbox_steps(state: OutboxState, mutation: OutboxMutation) -> Iterable[tuple[str, OutboxState]]:
    if state.terminal:
        return
    fixture = OUTBOX_CASES[state.scenario]
    if state.stage == "open":
        if fixture.object_kind == "symlink" and mutation != "outbox-follows-symlink":
            yield "O_NOFOLLOW rejects a symlink outbox file before any content bytes are consumed", _outbox_terminal(
                state,
                "error",
                state.events + ("open-O_RDONLY-O_NOFOLLOW", "errno-ELOOP"),
            )
            return
        if fixture.object_kind == "symlink":
            yield "mutation: the outbox open follows a symlink to external bytes", replace(
                state,
                stage="fstat",
                events=state.events + ("mutation-open-follows-symlink",),
                followed_symlink=True,
            )
            return
        yield "open the outbox object with O_NOFOLLOW", replace(
            state,
            stage="fstat",
            events=state.events + ("open-O_RDONLY-O_NOFOLLOW",),
        )
        return

    if mutation == "outbox-skips-fstat":
        size = {"under": 7, "exact": 8, "over": 9}[fixture.size]
        outcome = "too_large" if size > state.max_bytes else "ok"
        yield "mutation: content is read without validating the opened object type", _outbox_terminal(
            state,
            outcome,
            state.events + ("mutation-skip-fstat", "read-maxBytes-plus-one"),
            read_bytes=size,
            external_text_sent=state.followed_symlink and outcome == "ok",
            nonregular_read=fixture.object_kind == "fifo",
        )
        return

    events = state.events + ("fstat-opened-handle",)
    if fixture.object_kind == "fifo":
        yield "fstat rejects a non-regular outbox object before bounded reading", _outbox_terminal(
            state,
            "error",
            events + ("not-regular", "throw-unsafe-outbox-file"),
            fstat_checked=True,
        )
        return
    size = {"under": 7, "exact": 8, "over": 9}[fixture.size]
    outcome = "too_large" if size > state.max_bytes else "ok"
    yield "read at most maxBytes plus one after fstat and classify exact versus oversized bytes", _outbox_terminal(
        state,
        outcome,
        events + ("regular-file", "read-maxBytes-plus-one", "classify-exact-or-too-large"),
        fstat_checked=True,
        read_bytes=size,
        external_text_sent=state.followed_symlink and outcome == "ok",
    )


def outbox_reads_require_nofollow_regular_files_and_preserve_the_exact_byte_boundary(state: OutboxState) -> bool:
    if state.followed_symlink or state.external_text_sent or state.nonregular_read or state.truncated_accepted:
        return False
    if not state.terminal:
        return True
    fixture = OUTBOX_CASES[state.scenario]
    if fixture.object_kind != "regular":
        return state.outcome == "error" and state.read_bytes == 0
    if state.outcome == "error":
        return False
    expected = "too_large" if fixture.size == "over" else "ok"
    return state.fstat_checked and state.outcome == expected and state.read_bytes <= state.max_bytes + 1


def fmt_outbox(state: OutboxState) -> str:
    fixture = OUTBOX_CASES[state.scenario]
    return f"outboxobj[{fixture.object_kind}/{fixture.size}, out={state.outcome or state.stage}, bytes={state.read_bytes}, ext={state.external_text_sent}]"


# ── Machine 5: .rejected lifecycle retention ──


@dataclass(frozen=True)
class Artifact:
    key: str
    name: str
    suffix: str
    mtime: int


def _artifact_case(count: int, tie: bool = False) -> tuple[Artifact, ...]:
    artifacts = []
    for index in range(count):
        mtime = 100 if tie else index
        name = f"reply-{index:04d}.txt.{100 + index}.rejected"
        artifacts.append(Artifact(f"r{index}", name, ".rejected", mtime))
    artifacts.append(Artifact("ready", "ready.txt", ".txt", 0))
    artifacts.append(Artifact("note", "note.md", ".md", 0))
    return tuple(artifacts)


REJECTED_CASES = {
    "63-artifacts": _artifact_case(63),
    "64-artifacts": _artifact_case(64),
    "65-artifacts": _artifact_case(65),
    "70-artifacts": _artifact_case(70),
    "65-tie-artifacts": _artifact_case(65, tie=True),
}


@dataclass(frozen=True)
class RetentionState:
    scenario: str
    phase: str = "first"  # first / second / terminal
    remaining: tuple[Artifact, ...] | None = None
    retained: tuple[Artifact, ...] = ()
    cutoff: Artifact | None = None
    removed: frozenset[str] = frozenset()
    terminal: bool = False
    events: tuple[str, ...] = ()


def _retention_initial() -> tuple[RetentionState, ...]:
    return tuple(
        RetentionState(case, remaining=artifacts)
        for case, artifacts in REJECTED_CASES.items()
    )


RETENTION_INITIAL = _retention_initial()


def _retained_insert(retained: tuple[Artifact, ...], item: Artifact, limit: int) -> tuple[Artifact, ...]:
    out = tuple(sorted(retained + (item,), key=lambda a: (a.mtime, a.name)))
    if len(out) > limit:
        out = out[1:]
    return out


def _before_cutoff(item: Artifact, cutoff: Artifact) -> bool:
    return (item.mtime, item.name) < (cutoff.mtime, cutoff.name)


def _retention_steps(state: RetentionState, mutation: RejectedMutation) -> Iterable[tuple[str, RetentionState]]:
    if state.terminal:
        return
    remaining = state.remaining or ()
    if remaining:
        item = remaining[0]
        rest = remaining[1:]
        if state.phase == "first":
            if item.suffix != ".rejected":
                yield "the first pass ignores files outside the exact .rejected suffix", replace(state, remaining=rest)
                return
            limit = 10**9 if mutation == "retention-unbounded" else MAX_REJECTED
            yield "the first pass keeps the newest rejected artifacts in mtime then name order", replace(
                state,
                remaining=rest,
                retained=_retained_insert(state.retained, item, limit),
                events=state.events + (f"first-retain-{item.key}",),
            )
            return
        delete = False
        if item.suffix == ".rejected" and state.cutoff is not None:
            delete = _before_cutoff(item, state.cutoff)
        if mutation == "retention-deletes-ready" and item.key == "ready":
            delete = True
        if delete:
            yield "the second pass deletes only rejected artifacts strictly before the cutoff", replace(
                state,
                remaining=rest,
                removed=state.removed | {item.key},
                events=state.events + (f"delete-{item.key}",),
            )
        else:
            yield "the second pass preserves retained rejected and non-rejected files", replace(state, remaining=rest)
        return

    if state.phase == "first":
        if len(state.retained) < MAX_REJECTED and mutation != "retention-unbounded":
            yield "fewer than the lifecycle limit requires no second-pass deletion", replace(
                state,
                phase="second",
                remaining=REJECTED_CASES[state.scenario],
                events=state.events + ("below-limit-no-cutoff",),
            )
            return
        yield "the oldest retained artifact becomes the strict deletion cutoff", replace(
            state,
            phase="second",
            remaining=REJECTED_CASES[state.scenario],
            cutoff=state.retained[0] if state.retained else None,
            events=state.events + ("cutoff-selected",),
        )
        return

    if state.phase == "second":
        yield "rejected lifecycle pruning finishes after the second complete pass", replace(
            state,
            phase="terminal",
            terminal=True,
            remaining=(),
        )


def rejected_outbox_lifecycle_retains_at_most_64_and_exactly_64_when_more_exist(state: RetentionState) -> bool:
    if not state.terminal:
        return True
    initial = REJECTED_CASES[state.scenario]
    initial_rejected = sum(1 for item in initial if item.suffix == ".rejected")
    removed_rejected = sum(1 for key in state.removed if key.startswith("r"))
    remaining_rejected = initial_rejected - removed_rejected
    return remaining_rejected == min(initial_rejected, MAX_REJECTED)


def rejected_retention_preserves_newest_order_and_never_deletes_non_rejected_files(state: RetentionState) -> bool:
    if "ready" in state.removed or "note" in state.removed:
        return False
    if not state.terminal:
        return True
    initial = REJECTED_CASES[state.scenario]
    rejected = tuple(sorted((item for item in initial if item.suffix == ".rejected"), key=lambda a: (a.mtime, a.name)))
    expected_kept = frozenset(item.key for item in rejected[-MAX_REJECTED:])
    actual_kept = frozenset(item.key for item in rejected) - state.removed
    return actual_kept == expected_kept


def fmt_retention(state: RetentionState) -> str:
    return f"rejected[{state.scenario}/{state.phase}, retained={len(state.retained)}, removed={len(state.removed)}]"


# ── Harness ──


def _state_dir_check(invariant: str, predicate, mutation: StateDirMutation = "none"):
    return bfs_check(
        model=STATE_DIR_MODEL if mutation == "none" else f"{STATE_DIR_MODEL}/{mutation}",
        invariant=invariant,
        initial=STATE_DIR_INITIAL,
        successors=lambda state: _state_dir_steps(state, mutation),
        holds=predicate,
    )


def _state_read_check(invariant: str, predicate, mutation: StateReadMutation = "none"):
    return bfs_check(
        model=STATE_READ_MODEL if mutation == "none" else f"{STATE_READ_MODEL}/{mutation}",
        invariant=invariant,
        initial=STATE_READ_INITIAL,
        successors=lambda state: _state_read_steps(state, mutation),
        holds=predicate,
    )


def _identity_check(invariant: str, predicate, mutation: IdentityMutation = "none"):
    return bfs_check(
        model=IDENTITY_MODEL if mutation == "none" else f"{IDENTITY_MODEL}/{mutation}",
        invariant=invariant,
        initial=IDENTITY_INITIAL,
        successors=lambda state: _identity_steps(state, mutation),
        holds=predicate,
    )


def _outbox_check(invariant: str, predicate, mutation: OutboxMutation = "none"):
    return bfs_check(
        model=OUTBOX_OBJECT_MODEL if mutation == "none" else f"{OUTBOX_OBJECT_MODEL}/{mutation}",
        invariant=invariant,
        initial=OUTBOX_INITIAL,
        successors=lambda state: _outbox_steps(state, mutation),
        holds=predicate,
    )


def _retention_check(invariant: str, predicate, mutation: RejectedMutation = "none"):
    return bfs_check(
        model=REJECTED_MODEL if mutation == "none" else f"{REJECTED_MODEL}/{mutation}",
        invariant=invariant,
        initial=RETENTION_INITIAL,
        successors=lambda state: _retention_steps(state, mutation),
        holds=predicate,
    )


STATE_DIR_SPECS = (
    ("bridge state directory is real private and symlinks fail before chmod or use", bridge_state_directory_is_real_private_and_symlinks_fail_before_chmod_or_use),
)

STATE_READ_SPECS = (
    ("bridge state reads use nofollow fstat and private mode before parsing", bridge_state_reads_use_nofollow_fstat_and_private_mode_before_parsing),
    ("bridge state reads fail closed for symlink nonregular or overpermission objects", bridge_state_reads_fail_closed_for_symlink_nonregular_or_overpermission_objects),
)

IDENTITY_SPECS = (
    ("existing identity is reused or rejected never silently overwritten", existing_identity_is_reused_or_rejected_never_silently_overwritten),
    ("identity creation is secure exclusive and racy creators converge to the durable winner", identity_creation_is_secure_exclusive_and_racy_creators_converge_to_the_durable_winner),
)

OUTBOX_SPECS = (
    ("outbox reads require nofollow regular files and preserve the exact byte boundary", outbox_reads_require_nofollow_regular_files_and_preserve_the_exact_byte_boundary),
)

RETENTION_SPECS = (
    ("rejected outbox lifecycle retains at most 64 and exactly 64 when more exist", rejected_outbox_lifecycle_retains_at_most_64_and_exactly_64_when_more_exist),
    ("rejected retention preserves newest order and never deletes non rejected files", rejected_retention_preserves_newest_order_and_never_deletes_non_rejected_files),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_state_dir_check(name, predicate), fmt_state_dir, "proved") for name, predicate in STATE_DIR_SPECS]
        checks.extend((_state_read_check(name, predicate), fmt_state_read, "proved") for name, predicate in STATE_READ_SPECS)
        checks.extend((_identity_check(name, predicate), fmt_identity, "proved") for name, predicate in IDENTITY_SPECS)
        checks.extend((_outbox_check(name, predicate), fmt_outbox, "proved") for name, predicate in OUTBOX_SPECS)
        checks.extend((_retention_check(name, predicate), fmt_retention, "proved") for name, predicate in RETENTION_SPECS)
        return checks

    checks = []
    checks.append((_state_dir_check(
        "mutation following a symlink bridge state directory chmods or uses an unsafe object",
        bridge_state_directory_is_real_private_and_symlinks_fail_before_chmod_or_use,
        "state-dir-symlink-followed",
    ), fmt_state_dir, "counterexample"))
    for mutation, invariant, predicate in (
        ("state-read-follows-symlink", "mutation following a state-file symlink exposes external bytes", bridge_state_reads_use_nofollow_fstat_and_private_mode_before_parsing),
        ("state-read-skips-fstat-mode", "mutation skipping fstat or mode validation accepts unsafe state objects", bridge_state_reads_fail_closed_for_symlink_nonregular_or_overpermission_objects),
    ):
        checks.append((_state_read_check(invariant, predicate, mutation), fmt_state_read, "counterexample"))
    for mutation, invariant, predicate in (
        ("invalid-identity-overwritten", "mutation overwriting malformed identity hides corrupted durable keys", existing_identity_is_reused_or_rejected_never_silently_overwritten),
        ("identity-overwrite-existing", "mutation overwriting an existing winner breaks exclusive identity convergence", identity_creation_is_secure_exclusive_and_racy_creators_converge_to_the_durable_winner),
    ):
        checks.append((_identity_check(invariant, predicate, mutation), fmt_identity, "counterexample"))
    for mutation, invariant in (
        ("outbox-follows-symlink", "mutation following an outbox symlink can send external bytes"),
        ("outbox-skips-fstat", "mutation skipping outbox fstat accepts nonregular objects"),
    ):
        checks.append((_outbox_check(invariant, outbox_reads_require_nofollow_regular_files_and_preserve_the_exact_byte_boundary, mutation), fmt_outbox, "counterexample"))
    for mutation, invariant, predicate in (
        ("retention-unbounded", "mutation removing the rejected lifecycle cap retains unbounded artifacts", rejected_outbox_lifecycle_retains_at_most_64_and_exactly_64_when_more_exist),
        ("retention-deletes-ready", "mutation deleting ready outbound files crosses the suffix lifecycle boundary", rejected_retention_preserves_newest_order_and_never_deletes_non_rejected_files),
    ):
        checks.append((_retention_check(invariant, predicate, mutation), fmt_retention, "counterexample"))
    return checks
