"""Model 51 — Wave 106D XMTP database isolation and legacy copy recovery.

Grounding in Wave 106D (PR #328) on origin/main:

- ``workers/xmtp-member/src/helper/seats.ts`` maps every XMTP environment string
  through the closed SDK whitelist, falls back to ``dev``, creates only real
  directories, rejects symlink/non-directory database paths before chmod/copy,
  and repairs successful base/network directories to mode 0700.
- The same file copies legacy root database files with ``O_NOFOLLOW`` plus
  ``fstat`` on the opened source, an exclusive 0600 staging file, chmod, fsync,
  and rename only after every missing file is copied.  The legacy source and an
  already-present target are not overwritten.
- Copy staging is named with the process id and a random UUID.  Cleanup removes
  matching symlink artifacts immediately and matching directories only when the
  owning process is dead or the artifact is outside the 60 second active window.

Finite scope: filenames are symbolic database names, file bytes are equality
labels, and a post-scan race is represented by one symlink/FIFO swap.  The model
covers the security ordering and object-type boundaries, not SQLite bytes or the
full POSIX dirent type matrix.  Sequential retry is finite because staging is
always removed in the real path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

DB_MODEL = "wave106d-xmtp-db-env-private-directory-boundary"
COPY_MODEL = "wave106d-xmtp-legacy-copy-nofollow-staging-boundary"
CLEANUP_MODEL = "wave106d-xmtp-copy-staging-owner-window-cleanup"

DbMutation = Literal["none", "raw-env-path", "symlink-check-missing", "chmod-missing"]
CopyMutation = Literal["none", "nofollow-copy-removed", "overwrite-existing", "staging-left-behind"]
CleanupMutation = Literal["none", "cleanup-deletes-live-fresh", "cleanup-keeps-dead-stale"]

KNOWN_ENVS = frozenset(("local", "dev", "production", "testnet-staging", "testnet-dev", "testnet", "mainnet"))
COPY_ACTIVE_MS = 60_000


# ── Machine 1: environment normalization and private DB directory selection ──


@dataclass(frozen=True)
class DbFixture:
    env_input: str
    base_kind: str = "real"  # real / symlink / file
    child_kind: str = "absent"  # absent / real / symlink / file
    legacy_present: bool = False


DB_CASES = {
    "fresh-dev": DbFixture("dev"),
    "fresh-production": DbFixture("production"),
    "legacy-production-root": DbFixture("production", legacy_present=True),
    "legacy-dev-copy": DbFixture("dev", legacy_present=True),
    "padded-production": DbFixture(" PRODUCTION ", legacy_present=False),
    "hostile-traversal": DbFixture("../production"),
    "hostile-empty": DbFixture(""),
    "hostile-nul": DbFixture("dev\0production"),
    "base-symlink": DbFixture("dev", base_kind="symlink"),
    "base-regular-file": DbFixture("dev", base_kind="file"),
    "child-symlink": DbFixture("dev", child_kind="symlink", legacy_present=True),
    "child-regular-file": DbFixture("local", child_kind="file"),
}


@dataclass(frozen=True)
class DbState:
    scenario: str
    stage: str = "normalize"  # normalize / base / choose / child / copy / terminal
    effective: str = ""
    uses_root: bool = False
    terminal: bool = False
    success: bool = False
    error: str = ""
    events: tuple[str, ...] = ()
    base_chmod_0700: bool = False
    child_chmod_0700: bool = False
    copy_started: bool = False
    path_escape: bool = False


DB_INITIAL = tuple(DbState(case) for case in DB_CASES)


def _expected_env(value: str) -> str:
    normalized = value.strip().lower()
    return normalized if normalized in KNOWN_ENVS else "dev"


def _db_terminal(state: DbState, success: bool, error: str = "", events: tuple[str, ...] | None = None, **updates) -> DbState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        success=success,
        error=error,
        events=state.events if events is None else events,
        **updates,
    )


def _unsafe_db_object(fixture: DbFixture) -> bool:
    return fixture.base_kind != "real" or fixture.child_kind in {"symlink", "file"}


def _db_steps(state: DbState, mutation: DbMutation) -> Iterable[tuple[str, DbState]]:
    if state.terminal:
        return
    fixture = DB_CASES[state.scenario]

    if state.stage == "normalize":
        if mutation == "raw-env-path":
            effective = fixture.env_input
            event = "mutation-raw-env-used-as-path"
        else:
            effective = _expected_env(fixture.env_input)
            event = "normalize-trim-lowercase-whitelist-or-dev"
        yield "normalize the requested XMTP environment before any path is built", replace(
            state,
            stage="base",
            effective=effective,
            events=state.events + (event,),
        )
        return

    if state.stage == "base":
        events = state.events + ("mkdir-base-0700", "lstat-base")
        if fixture.base_kind != "real":
            if mutation == "symlink-check-missing":
                yield "mutation: a symlink or non-directory base is chmodded and used", replace(
                    state,
                    stage="choose",
                    events=events + ("mutation-base-type-check-skipped", "chmod-base-0700"),
                    base_chmod_0700=True,
                )
            else:
                yield "the base lstat rejects a symlink or non-directory before chmod or copying", _db_terminal(
                    state,
                    False,
                    "insecure_xmtp_db_directory",
                    events + ("throw-insecure-base-before-chmod",),
                )
            return
        chmodded = mutation != "chmod-missing"
        yield "the real base directory is validated and repaired to mode 0700", replace(
            state,
            stage="choose",
            events=events + (("chmod-base-0700",) if chmodded else ("mutation-base-chmod-missing",)),
            base_chmod_0700=chmodded,
        )
        return

    if state.stage == "choose":
        uses_root = state.effective == "production" and fixture.legacy_present
        path_escape = False if uses_root else state.effective not in KNOWN_ENVS
        yield "choose the exact production legacy root exception or the whitelisted network child", replace(
            state,
            stage="child",
            uses_root=uses_root,
            path_escape=path_escape,
            events=state.events + (("select-production-legacy-root",) if uses_root else (f"select-network-child-{state.effective}",)),
        )
        return

    if state.stage == "child":
        if state.uses_root:
            yield "the production legacy root is returned without creating a network child", _db_terminal(
                state,
                True,
                events=state.events + ("return-base",),
            )
            return
        events = state.events + ("mkdir-network-0700", "lstat-network")
        if fixture.child_kind in {"symlink", "file"}:
            if mutation == "symlink-check-missing":
                yield "mutation: a symlink or non-directory network child is chmodded and used", replace(
                    state,
                    stage="copy",
                    events=events + ("mutation-child-type-check-skipped", "chmod-network-0700"),
                    child_chmod_0700=True,
                )
            else:
                yield "the network child lstat rejects a symlink or non-directory before chmod or copying", _db_terminal(
                    state,
                    False,
                    "insecure_xmtp_db_directory",
                    events + ("throw-insecure-network-before-chmod",),
                )
            return
        chmodded = mutation != "chmod-missing"
        yield "the real network directory is validated and repaired to mode 0700", replace(
            state,
            stage="copy",
            events=events + (("chmod-network-0700",) if chmodded else ("mutation-network-chmod-missing",)),
            child_chmod_0700=chmodded,
        )
        return

    if state.stage == "copy":
        events = state.events
        copy_started = state.copy_started
        if fixture.legacy_present:
            events += ("copy-legacy-xmtp-db",)
            copy_started = True
        yield "the validated private network directory is returned after the legacy copy boundary", _db_terminal(
            state,
            True,
            events=events + ("return-network-child",),
            copy_started=copy_started,
        )


def effective_xmtp_env_is_closed_to_the_sdk_whitelist_with_dev_fallback(state: DbState) -> bool:
    if state.effective and state.effective not in KNOWN_ENVS:
        return False
    if not state.terminal or not state.success:
        return True
    return state.effective == _expected_env(DB_CASES[state.scenario].env_input)


def db_directories_stay_inside_base_and_production_legacy_root_is_the_only_root_exception(state: DbState) -> bool:
    if state.path_escape:
        return False
    if not state.terminal or not state.success:
        return True
    fixture = DB_CASES[state.scenario]
    normalized = _expected_env(fixture.env_input)
    if state.uses_root:
        return normalized == "production" and fixture.legacy_present
    if normalized == "production" and fixture.legacy_present:
        return False
    return state.effective in KNOWN_ENVS


def symlink_or_non_directory_db_paths_fail_closed_before_chmod_or_copy(state: DbState) -> bool:
    fixture = DB_CASES[state.scenario]
    if not _unsafe_db_object(fixture):
        return True
    if fixture.base_kind != "real" and (state.base_chmod_0700 or state.copy_started):
        return False
    if fixture.child_kind in {"symlink", "file"} and (state.child_chmod_0700 or state.copy_started):
        return False
    return not (state.terminal and state.success)


def successful_db_paths_repair_base_and_network_modes_before_use_or_copy(state: DbState) -> bool:
    if state.copy_started and not (state.base_chmod_0700 and state.child_chmod_0700):
        return False
    if not state.terminal or not state.success:
        return True
    if not state.base_chmod_0700:
        return False
    return state.child_chmod_0700 or state.uses_root


def fmt_db(state: DbState) -> str:
    fixture = DB_CASES[state.scenario]
    return (
        f"xmtpdb[{state.scenario}/{state.stage}, env={fixture.env_input!r}->{state.effective or '-'}, "
        f"root={state.uses_root}, chmod={state.base_chmod_0700}/{state.child_chmod_0700}, err={state.error or '-'}]"
    )


# ── Machine 2: no-follow legacy copy, private staging, and target preservation ──


@dataclass(frozen=True)
class CopyFixture:
    files: tuple[tuple[str, str], ...]
    existing: frozenset[str] = frozenset()
    race: str = "none"  # none / symlink / fifo
    crash_after_copy: bool = False


COPY_CASES = {
    "single-regular-missing": CopyFixture((("xmtp-a.db3", "bytes-a"),)),
    "two-regular-one-existing": CopyFixture(
        (("xmtp-a.db3", "bytes-a"), ("xmtp-b.db3", "bytes-b")),
        existing=frozenset(("xmtp-a.db3",)),
    ),
    "raced-symlink-source": CopyFixture((("xmtp-link.db3", "inside"),), race="symlink"),
    "raced-fifo-source": CopyFixture((("xmtp-fifo.db3", "inside"),), race="fifo"),
    "crash-after-copy": CopyFixture((("xmtp-crash.db3", "bytes-c"),), crash_after_copy=True),
}


@dataclass(frozen=True)
class CopyState:
    scenario: str
    stage: str = "scan"  # scan / stage / copy / rename / cleanup / terminal
    missing: tuple[tuple[str, str], ...] = ()
    copy_index: int = 0
    copied: tuple[str, ...] = ()
    renamed: tuple[str, ...] = ()
    staging_exists: bool = False
    staging_has_uuid: bool = False
    staging_mode_0700: bool = False
    terminal: bool = False
    success: bool = False
    error: str = ""
    events: tuple[str, ...] = ()
    byte_exact: bool = True
    target_mode_0600: bool = True
    fsync_before_rename: bool = True
    original_retained: bool = True
    existing_preserved: bool = True
    existing_overwritten: bool = False
    unsafe_target_write: bool = False
    nonregular_copy_accepted: bool = False


COPY_INITIAL = tuple(CopyState(case) for case in COPY_CASES)


def _copy_terminal(state: CopyState, success: bool, error: str = "", events: tuple[str, ...] | None = None, **updates) -> CopyState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        success=success,
        error=error,
        events=state.events if events is None else events,
        **updates,
    )


def _copy_steps(state: CopyState, mutation: CopyMutation) -> Iterable[tuple[str, CopyState]]:
    if state.terminal:
        return
    fixture = COPY_CASES[state.scenario]

    if state.stage == "scan":
        files = fixture.files if mutation == "overwrite-existing" else tuple(
            item for item in fixture.files if item[0] not in fixture.existing
        )
        yield "scan sorted legacy database names and copy only names missing from the target", replace(
            state,
            stage="stage",
            missing=files,
            events=state.events + (f"scan-missing-{len(files)}",),
        )
        return

    if state.stage == "stage":
        if not state.missing:
            yield "no missing legacy database requires copying", _copy_terminal(
                state,
                True,
                events=state.events + ("no-copy-needed",),
            )
            return
        yield "create a private staging directory named with the process id and a random UUID", replace(
            state,
            stage="copy",
            staging_exists=True,
            staging_has_uuid=True,
            staging_mode_0700=True,
            events=state.events + ("mkdir-.copy-pid-randomUUID-0700",),
        )
        return

    if state.stage == "copy":
        if state.copy_index < len(state.missing):
            name, inside = state.missing[state.copy_index]
            raced_unsafe = state.copy_index == 0 and fixture.race in {"symlink", "fifo"}
            if raced_unsafe and mutation != "nofollow-copy-removed":
                yield "O_NOFOLLOW plus fstat rejects a raced symlink or non-regular source before target bytes are written", replace(
                    state,
                    stage="cleanup",
                    error="insecure_xmtp_db_file",
                    events=state.events + ("open-source-O_NOFOLLOW", "fstat-source-not-regular", "throw-before-target-write"),
                )
                return
            if raced_unsafe:
                yield "mutation: the raced symlink or FIFO source is opened and copied", replace(
                    state,
                    copy_index=state.copy_index + 1,
                    copied=state.copied + (name,),
                    byte_exact=False,
                    unsafe_target_write=True,
                    nonregular_copy_accepted=True,
                    existing_overwritten=state.existing_overwritten or name in fixture.existing,
                    existing_preserved=False if name in fixture.existing else state.existing_preserved,
                    events=state.events + ("mutation-open-follows-or-skips-fstat", f"mutation-copy-unsafe-{name}"),
                )
                return
            overwrote = name in fixture.existing
            yield "copy the opened regular source byte-exact into an exclusive 0600 staging file, chmod and fsync it", replace(
                state,
                copy_index=state.copy_index + 1,
                copied=state.copied + (name,),
                existing_overwritten=state.existing_overwritten or overwrote,
                existing_preserved=False if overwrote else state.existing_preserved,
                events=state.events + (
                    "open-source-O_NOFOLLOW",
                    "fstat-source-regular",
                    "open-staging-target-O_EXCL-0600",
                    f"copy-{inside}-byte-exact",
                    "chmod-target-0600",
                    "fsync-target",
                ),
            )
            return
        yield "all missing files are completely copied before the first rename", replace(
            state,
            stage="rename",
            events=state.events + ("all-copies-complete-before-rename",),
        )
        return

    if state.stage == "rename":
        if fixture.crash_after_copy:
            yield "a crash after copying reaches finally and removes the private staging tree", replace(
                state,
                stage="cleanup",
                error="simulated-crash-before-rename",
                events=state.events + ("crash-before-rename",),
            )
            return
        yield "rename complete staged files into the environment directory without deleting legacy originals", replace(
            state,
            stage="cleanup",
            renamed=state.copied,
            events=state.events + tuple(f"rename-complete-{name}" for name in state.copied) + ("legacy-original-retained",),
        )
        return

    if state.stage == "cleanup":
        if mutation == "staging-left-behind":
            yield "mutation: finally does not remove the staging tree", _copy_terminal(
                state,
                state.error == "",
                state.error,
                state.events + ("mutation-staging-left-behind",),
                staging_exists=True,
            )
            return
        yield "finally removes the staging tree on success and on failure", _copy_terminal(
            state,
            state.error == "",
            state.error,
            state.events + ("rm-staging-recursive-force",),
            staging_exists=False,
        )


def legacy_copies_are_byte_exact_private_and_never_overwrite_sources_or_existing_targets(state: CopyState) -> bool:
    if state.existing_overwritten or not state.existing_preserved or not state.original_retained:
        return False
    if not state.terminal or not state.success:
        return True
    fixture = COPY_CASES[state.scenario]
    if not state.missing:
        return True
    return state.byte_exact and state.target_mode_0600 and state.fsync_before_rename and len(state.renamed) == len(state.missing)


def raced_symlink_or_nonregular_legacy_sources_fail_before_target_bytes_are_written(state: CopyState) -> bool:
    fixture = COPY_CASES[state.scenario]
    if fixture.race == "none":
        return True
    if state.unsafe_target_write or state.nonregular_copy_accepted:
        return False
    if state.terminal and state.success:
        return False
    return True


def copy_staging_is_uuid_private_complete_before_rename_and_always_removed(state: CopyState) -> bool:
    if state.staging_exists and not (state.staging_has_uuid and state.staging_mode_0700):
        return False
    if "all-copies-complete-before-rename" in state.events:
        complete = state.events.index("all-copies-complete-before-rename")
        first_rename = next((i for i, event in enumerate(state.events) if event.startswith("rename-complete-")), None)
        if first_rename is not None and first_rename < complete:
            return False
    if not state.terminal:
        return True
    return not state.staging_exists


def fmt_copy(state: CopyState) -> str:
    return (
        f"legacycopy[{state.scenario}/{state.stage}, missing={len(state.missing)}, copied={len(state.copied)}, "
        f"renamed={len(state.renamed)}, staging={state.staging_exists}, unsafe={state.unsafe_target_write}, err={state.error or '-'}]"
    )


# ── Machine 3: copy artifact owner/time-window cleanup ──


@dataclass(frozen=True)
class CopyArtifact:
    key: str
    matching: bool
    object_kind: str  # directory / symlink / file
    pid_alive: bool = False
    age_ms: int = 0


CLEANUP_FIXTURE = (
    CopyArtifact("dead-fresh", True, "directory", pid_alive=False, age_ms=1_000),
    CopyArtifact("dead-stale", True, "directory", pid_alive=False, age_ms=120_000),
    CopyArtifact("live-fresh", True, "directory", pid_alive=True, age_ms=1_000),
    CopyArtifact("live-stale", True, "directory", pid_alive=True, age_ms=120_000),
    CopyArtifact("matching-symlink", True, "symlink", pid_alive=True, age_ms=1_000),
    CopyArtifact("matching-regular-file", True, "file", pid_alive=False, age_ms=120_000),
    CopyArtifact("malformed-copy-name", False, "directory", pid_alive=False, age_ms=120_000),
    CopyArtifact("unrelated-file", False, "file", pid_alive=False, age_ms=120_000),
)

EXPECTED_REMOVED = frozenset(("dead-fresh", "dead-stale", "live-stale", "matching-symlink"))
EXPECTED_PRESERVED = frozenset(item.key for item in CLEANUP_FIXTURE) - EXPECTED_REMOVED


@dataclass(frozen=True)
class CleanupState:
    remaining: tuple[CopyArtifact, ...] = CLEANUP_FIXTURE
    removed: frozenset[str] = frozenset()
    terminal: bool = False
    events: tuple[str, ...] = ()


CLEANUP_INITIAL = (CleanupState(),)


def _real_cleanup_removes(item: CopyArtifact) -> bool:
    if not item.matching:
        return False
    if item.object_kind == "symlink":
        return True
    if item.object_kind != "directory":
        return False
    active = item.pid_alive and item.age_ms <= COPY_ACTIVE_MS
    return not active


def _cleanup_steps(state: CleanupState, mutation: CleanupMutation) -> Iterable[tuple[str, CleanupState]]:
    if state.terminal:
        return
    if not state.remaining:
        yield "cleanup finishes after classifying every directory entry independently", replace(state, terminal=True)
        return
    item = state.remaining[0]
    remove = _real_cleanup_removes(item)
    if mutation == "cleanup-deletes-live-fresh" and item.key == "live-fresh":
        remove = True
    if mutation == "cleanup-keeps-dead-stale" and item.key in {"dead-fresh", "dead-stale", "live-stale"}:
        remove = False
    action = "remove stale dead-process or symlink copy artifact" if remove else "preserve live fresh malformed or non-directory artifact"
    yield action, replace(
        state,
        remaining=state.remaining[1:],
        removed=state.removed | ({item.key} if remove else frozenset()),
        events=state.events + ((f"remove-{item.key}",) if remove else (f"preserve-{item.key}",)),
    )


def copy_cleanup_removes_dead_or_old_artifacts_but_preserves_live_fresh_and_unrelated_objects(state: CleanupState) -> bool:
    if "live-fresh" in state.removed or "malformed-copy-name" in state.removed or "unrelated-file" in state.removed or "matching-regular-file" in state.removed:
        return False
    if not state.terminal:
        return True
    return state.removed == EXPECTED_REMOVED


def fmt_cleanup(state: CleanupState) -> str:
    return f"copycleanup[remaining={len(state.remaining)}, removed={sorted(state.removed)}]"


# ── Harness ──


def _db_check(invariant: str, predicate, mutation: DbMutation = "none"):
    return bfs_check(
        model=DB_MODEL if mutation == "none" else f"{DB_MODEL}/{mutation}",
        invariant=invariant,
        initial=DB_INITIAL,
        successors=lambda state: _db_steps(state, mutation),
        holds=predicate,
    )


def _copy_check(invariant: str, predicate, mutation: CopyMutation = "none"):
    return bfs_check(
        model=COPY_MODEL if mutation == "none" else f"{COPY_MODEL}/{mutation}",
        invariant=invariant,
        initial=COPY_INITIAL,
        successors=lambda state: _copy_steps(state, mutation),
        holds=predicate,
    )


def _cleanup_check(invariant: str, predicate, mutation: CleanupMutation = "none"):
    return bfs_check(
        model=CLEANUP_MODEL if mutation == "none" else f"{CLEANUP_MODEL}/{mutation}",
        invariant=invariant,
        initial=CLEANUP_INITIAL,
        successors=lambda state: _cleanup_steps(state, mutation),
        holds=predicate,
    )


DB_SPECS = (
    ("effective xmtp env is closed to the sdk whitelist with dev fallback", effective_xmtp_env_is_closed_to_the_sdk_whitelist_with_dev_fallback),
    ("db directories stay inside base and production legacy root is the only root exception", db_directories_stay_inside_base_and_production_legacy_root_is_the_only_root_exception),
    ("symlink or non directory db paths fail closed before chmod or copy", symlink_or_non_directory_db_paths_fail_closed_before_chmod_or_copy),
    ("successful db paths repair base and network modes before use or copy", successful_db_paths_repair_base_and_network_modes_before_use_or_copy),
)

COPY_SPECS = (
    ("legacy copies are byte exact private and never overwrite sources or existing targets", legacy_copies_are_byte_exact_private_and_never_overwrite_sources_or_existing_targets),
    ("raced symlink or nonregular legacy sources fail before target bytes are written", raced_symlink_or_nonregular_legacy_sources_fail_before_target_bytes_are_written),
    ("copy staging is uuid private complete before rename and always removed", copy_staging_is_uuid_private_complete_before_rename_and_always_removed),
)

CLEANUP_SPECS = (
    ("copy cleanup removes dead or old artifacts but preserves live fresh and unrelated objects", copy_cleanup_removes_dead_or_old_artifacts_but_preserves_live_fresh_and_unrelated_objects),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_db_check(name, predicate), fmt_db, "proved") for name, predicate in DB_SPECS]
        checks.extend((_copy_check(name, predicate), fmt_copy, "proved") for name, predicate in COPY_SPECS)
        checks.extend((_cleanup_check(name, predicate), fmt_cleanup, "proved") for name, predicate in CLEANUP_SPECS)
        return checks

    db_variants = (
        ("raw-env-path", "mutation using the raw environment as a path escapes the SDK whitelist", effective_xmtp_env_is_closed_to_the_sdk_whitelist_with_dev_fallback),
        ("raw-env-path", "mutation using the raw environment as a path escapes the database base boundary", db_directories_stay_inside_base_and_production_legacy_root_is_the_only_root_exception),
        ("symlink-check-missing", "mutation skipping lstat type rejection chmods or copies through an unsafe database path", symlink_or_non_directory_db_paths_fail_closed_before_chmod_or_copy),
        ("chmod-missing", "mutation omitting chmod leaves a successful database directory outside mode 0700", successful_db_paths_repair_base_and_network_modes_before_use_or_copy),
    )
    copy_variants = (
        ("overwrite-existing", "mutation copying over an existing target destroys the already isolated database", legacy_copies_are_byte_exact_private_and_never_overwrite_sources_or_existing_targets),
        ("nofollow-copy-removed", "mutation removing O_NOFOLLOW or fstat copies a raced nonregular legacy source", raced_symlink_or_nonregular_legacy_sources_fail_before_target_bytes_are_written),
        ("staging-left-behind", "mutation leaving staging behind violates crash recovery cleanup", copy_staging_is_uuid_private_complete_before_rename_and_always_removed),
    )
    cleanup_variants = (
        ("cleanup-deletes-live-fresh", "mutation deleting a live fresh staging directory races an active copier", copy_cleanup_removes_dead_or_old_artifacts_but_preserves_live_fresh_and_unrelated_objects),
        ("cleanup-keeps-dead-stale", "mutation preserving dead stale staging artifacts fails crash recovery", copy_cleanup_removes_dead_or_old_artifacts_but_preserves_live_fresh_and_unrelated_objects),
    )

    checks = []
    for mutation, invariant, predicate in db_variants:
        checks.append((_db_check(invariant, predicate, mutation), fmt_db, "counterexample"))
    for mutation, invariant, predicate in copy_variants:
        checks.append((_copy_check(invariant, predicate, mutation), fmt_copy, "counterexample"))
    for mutation, invariant, predicate in cleanup_variants:
        checks.append((_cleanup_check(invariant, predicate, mutation), fmt_cleanup, "counterexample"))
    return checks
