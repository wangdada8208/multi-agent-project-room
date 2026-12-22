"""Model 39 — repository Git sandboxing, streaming bounds, and gateway/public door gates.

Grounding (real source at the rebased origin/main e5fae13, anchored by formal/source_anchors.py):

- ``backend/app/repository/routes.py`` resolves the configured repository root,
  rejects a symlinked room directory before resolution, requires the resolved
  repository to be an exact direct child named by ``room_id``, requires real
  directory metadata, and rejects symlinked or non-directory ``.git`` metadata
  before constructing ``GitService``.  Every endpoint awaits ``require_role``
  before calling that resolver.
- ``backend/app/repository/service.py`` invokes Git as fixed argv with
  command-line ``-c`` overrides for repository-controlled execution and pager
  surfaces.  It sets ``GIT_TERMINAL_PROMPT=0``, disables system and global Git
  configuration, starts the process in a new session, enforces a ten-second
  monotonic deadline, caps retained stdout at 64 KiB and stderr at 8 KiB, and
  kills the process group on timeout or stdout overflow.  ``_complete_lines``
  drops a byte-truncated unterminated tail line and caps list output at 1000
  rows.  ``log`` clamps the caller limit to 1..50, uses NUL framing, requires
  the empty terminator field before emitting a commit, and bounds author,
  email, and subject fields at 256/254/512 characters.
- ``backend/app/gateway/routes.py`` sanitizes public deployment metadata with
  ``urlsplit``: only HTTP and HTTPS survive, userinfo, query, and fragment are
  omitted, IPv6 hosts are bracketed, invalid ports fail closed, and
  ``/health/details`` emits only the sanitized URL.  The public database
  health payload uses the fixed safe strings from ``check_database_connection``.

Wave 93B is merged at this base.  Machine 3 therefore also models the merged
frontend boundaries: ``FIRST_SCREEN_GZIP_BUDGET_BYTES = 100_000``, the entry
6 KiB budget and lazy-Landing shape, Drawer close-button focus and trigger
focus restoration, and the XmtpUnlock destructive-reset IME guard.

Finite scope and honesty boundary: the path machine uses a representative
finite Linux pathname corpus covering traversal, missing and wrong-type
metadata, direct real repositories, symlinked room directories, and symlinked
``.git`` metadata.  It models the symlink gate as an independent
defense-in-depth boundary, because the canonical direct-child check also
rejects ordinary escaping symlinks.  It does not model a concurrently mutated
repository root, bind mounts, or filesystems with case-insensitive or aliasing
semantics.  The process machine uses one-second abstract clock quanta up to
the anchored ten-second deadline.  The stream machine enumerates chunk sizes
chosen around exact byte boundaries; it proves the accumulator algebra for
those boundaries rather than every possible byte length.  Line, log, and file
parsers run the same branching structure as the service over finite corpora
that include exact caps, over-cap inputs, unterminated tails, missing NUL
terminators, empty hashes, overlong fields, invalid limits, and more rows than
the 1000-row cap.  SQL, FastAPI dependency injection, and database row access
are represented by explicit route gate states for all four repository
endpoints, all role classes, activity states, and authentication states.  The
URL machine uses Python's real ``urlsplit``/``urlunsplit`` implementation over
a finite adversarial corpus.  First-screen fixtures treat gzip measurements as
finite measured inputs while following the merged checker branches exactly;
they cover exact and over-budget totals, direct WASM or Landing assets, lazy
chunk cardinality, missing references, exact and over-budget entries, and
landing markers.  Drawer states cover normal close, open-time unmount, a
disconnected trigger, and reopening with a new trigger.  IME states cover
composition Enter, keyCode-229 Enter, plain Enter, and non-Enter keys.  The
model does not claim coverage outside those corpora.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from modelcheck import bfs_check

SandboxMutation = Literal[
    "none",
    "raw-symlink-check-removed",
    "canonical-direct-check-removed",
    "git-symlink-check-removed",
    "git-dir-required-removed",
    "fsmonitor-override-removed",
    "diff-external-override-removed",
    "terminal-prompt-enabled",
    "timeout-no-kill",
]
StreamMutation = Literal[
    "none",
    "output-cap-removed",
    "stderr-cap-removed",
    "truncation-does-not-kill",
    "partial-tail-retained",
    "list-cap-removed",
    "log-limit-clamp-removed",
    "partial-log-commit-retained",
    "log-field-caps-removed",
]
GatewayMutation = Literal[
    "none",
    "scheme-filter-removed",
    "credentials-query-fragment-retained",
    "ipv6-brackets-removed",
    "raw-url-in-health",
    "service-before-role",
    "access-gate-removed",
    "first-screen-budget-raised-102k",
    "landing-shape-check-removed",
    "entry-budget-and-marker-checks-removed",
    "drawer-restore-focus-removed",
    "ime-composition-ignored",
]

SANDBOX_MODEL = "repository-git-sandbox-and-symlink-isolation"
STREAM_MODEL = "repository-git-streaming-bounds-and-log-framing"
GATEWAY_MODEL = "gateway-public-url-sanitization-and-first-screen-budget-gate"

GIT_TIMEOUT_MS = 10_000
MAX_OUTPUT_BYTES = 64 * 1024
MAX_STDERR_BYTES = 8 * 1024
MAX_LIST_ENTRIES = 1000
MAX_AUTHOR_CHARS = 256
MAX_EMAIL_CHARS = 254
MAX_SUBJECT_CHARS = 512
ENTRY_GZIP_BUDGET_BYTES = 6_000
FIRST_SCREEN_GZIP_BUDGET_BYTES = 100_000


# ── Machine 1: repository Git sandbox and symlink isolation ─────────────────


@dataclass(frozen=True)
class PathFixture:
    scenario: str
    room_id: str
    raw_symlink: bool
    canonical_parent_root: bool
    canonical_name_matches: bool
    target_is_dir: bool
    git_symlink: bool
    git_is_dir: bool


PATH_FIXTURES = {
    fixture.scenario: fixture
    for fixture in (
        PathFixture("valid-direct", "room", False, True, True, True, False, True),
        PathFixture("valid-numeric-name", "room-8208", False, True, True, True, False, True),
        PathFixture("traversal-dotdot", "..", False, False, False, False, False, False),
        PathFixture("traversal-parent-file", "../victim", False, False, False, False, False, False),
        PathFixture("absolute-path", "/tmp/victim", False, False, False, False, False, False),
        PathFixture("nested-room-id", "nested/room", False, False, False, True, False, True),
        PathFixture("symlink-room-outside", "room-link", True, False, True, True, False, True),
        PathFixture("symlink-room-nested", "nested-link", True, False, True, True, False, True),
        PathFixture("missing-target", "missing", False, True, True, False, False, False),
        PathFixture("file-target", "file-room", False, True, True, False, False, False),
        PathFixture("git-symlink", "git-link", False, True, True, True, True, True),
        PathFixture("git-file", "git-file", False, True, True, True, False, False),
        PathFixture("git-missing", "git-missing", False, True, True, True, False, False),
    )
}

EXEC_QUERIES = {
    "status": ("status", "--short", "--untracked-files=all", "--ignore-submodules=none"),
    "branch": ("branch", "--show-current"),
    "log": (
        "log",
        "-10",
        "--pretty=format:%H%x00%<(256,trunc)%an%x00%<(254,trunc)%ae%x00%ad%x00%<(512,trunc)%s%x00",
        "--date=iso-strict",
        "-z",
    ),
    "diff": ("diff", "--name-status", "--ignore-submodules=none"),
}

GIT_CONFIG_ARGS = (
    ("core.fsmonitor", "false"),
    ("color.ui", "false"),
    ("core.untrackedcache", "false"),
    ("core.pager", "cat"),
    ("pager.status", "false"),
    ("pager.diff", "false"),
    ("pager.log", "false"),
    ("diff.external", ""),
    ("log.showSignature", "false"),
)


@dataclass(frozen=True)
class SandboxState:
    kind: str  # path / exec / process
    scenario: str
    stage: str = "start"
    room_id: str = ""
    rejection_reason: str = ""
    raw_symlink_gate: str = "pending"  # pending / rejected / passed / skipped
    canonical_gate: str = "pending"
    git_metadata_gate: str = "pending"
    service_constructed: bool = False
    service_root: str = ""

    query_name: str = ""
    query_args: tuple[str, ...] = ()
    argv: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()
    shell_used: bool = False
    repo_controlled_execution_possible: bool = False

    elapsed_ms: int = 0
    completion_ms: int = -1
    process_alive: bool = False
    child_alive: bool = False
    group_kill_sent: bool = False
    timed_out: bool = False
    result_emitted: bool = False
    terminal: bool = False


def _sandbox_initial_states() -> tuple[SandboxState, ...]:
    states = [
        SandboxState(kind="path", scenario=fixture.scenario, room_id=fixture.room_id)
        for fixture in PATH_FIXTURES.values()
    ]
    states.extend(
        SandboxState(kind="exec", scenario=name, query_name=name, query_args=args)
        for name, args in EXEC_QUERIES.items()
    )
    states.extend(
        [
            SandboxState(kind="process", scenario="timeout-with-spawned-child", completion_ms=-1),
            SandboxState(kind="process", scenario="timeout-without-child", completion_ms=-1),
            SandboxState(kind="process", scenario="normal-completion", completion_ms=2_000),
        ]
    )
    return tuple(states)


SANDBOX_INITIAL = _sandbox_initial_states()


def _path_successors(state: SandboxState, mutation: SandboxMutation):
    fixture = PATH_FIXTURES[state.scenario]
    raw_symlink = bool(fixture.raw_symlink)
    canonical_ok = bool(fixture.canonical_parent_root) and bool(fixture.canonical_name_matches)
    target_is_dir = bool(fixture.target_is_dir)
    git_symlink = bool(fixture.git_symlink)
    git_is_dir = bool(fixture.git_is_dir)

    if state.stage == "start":
        if raw_symlink and mutation != "raw-symlink-check-removed":
            nxt = replace(
                state,
                stage="rejected",
                rejection_reason="raw-room-symlink",
                raw_symlink_gate="rejected",
                terminal=True,
            )
            return [("reject the symlinked room directory before resolution", nxt)]
        gate = "skipped" if raw_symlink else "passed"
        return [("pass the raw symlink boundary", replace(state, stage="canonical", raw_symlink_gate=gate))]

    if state.stage == "canonical":
        direct_ok = canonical_ok and target_is_dir
        if not direct_ok and mutation != "canonical-direct-check-removed":
            nxt = replace(
                state,
                stage="rejected",
                rejection_reason="not-canonical-direct-directory",
                canonical_gate="rejected",
                terminal=True,
            )
            return [("reject a traversal alias non-directory or non-direct child", nxt)]
        gate = "skipped" if not direct_ok else "passed"
        return [("pass canonical direct-child validation", replace(state, stage="git-metadata", canonical_gate=gate))]

    if state.stage == "git-metadata":
        symlink_bad = git_symlink and mutation != "git-symlink-check-removed"
        type_bad = not git_is_dir and mutation != "git-dir-required-removed"
        if symlink_bad or type_bad:
            reason = "git-symlink" if symlink_bad else "git-not-directory"
            nxt = replace(
                state,
                stage="rejected",
                rejection_reason=reason,
                git_metadata_gate="rejected",
                terminal=True,
            )
            return [("reject symlinked or non-directory .git metadata", nxt)]
        gate = "skipped" if (git_symlink or not git_is_dir) else "passed"
        nxt = replace(
            state,
            stage="service",
            git_metadata_gate=gate,
            service_constructed=True,
            service_root="/repositories/" + state.room_id,
            terminal=True,
        )
        return [("construct GitService only for the validated canonical repository", nxt)]
    return []


def _git_config_pairs(mutation: SandboxMutation) -> tuple[tuple[str, str], ...]:
    pairs = []
    for key, value in GIT_CONFIG_ARGS:
        if mutation == "fsmonitor-override-removed" and key == "core.fsmonitor":
            continue
        if mutation == "diff-external-override-removed" and key == "diff.external":
            continue
        pairs.append((key, value))
    return tuple(pairs)


def _exec_successors(state: SandboxState, mutation: SandboxMutation):
    if state.stage != "start":
        return []
    argv_parts = ["git"]
    for key, value in _git_config_pairs(mutation):
        argv_parts.extend(["-c", f"{key}={value}"])
    argv_parts.extend(state.query_args)
    env = {
        "GIT_PAGER": "cat",
        "PAGER": "cat",
        "GIT_TERMINAL_PROMPT": "1" if mutation == "terminal-prompt-enabled" else "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    config = dict(_git_config_pairs(mutation))
    repo_execution_possible = not (
        config.get("core.fsmonitor") == "false"
        and config.get("diff.external") == ""
        and config.get("core.pager") == "cat"
        and config.get("log.showSignature") == "false"
    )
    nxt = replace(
        state,
        stage="terminal",
        argv=tuple(argv_parts),
        env=tuple(env.items()),
        shell_used=False,
        repo_controlled_execution_possible=repo_execution_possible,
        terminal=True,
    )
    return [("spawn fixed-argv Git with command-line config and a closed environment", nxt)]


def _process_successors(state: SandboxState, mutation: SandboxMutation):
    if state.terminal:
        return []
    if state.stage == "start":
        nxt = replace(
            state,
            stage="running",
            process_alive=True,
            child_alive=state.scenario == "timeout-with-spawned-child",
        )
        return [("start the read-only Git process in its own session", nxt)]
    if state.stage == "running":
        if state.completion_ms >= 0 and state.elapsed_ms >= state.completion_ms:
            nxt = replace(
                state,
                stage="terminal",
                process_alive=False,
                child_alive=False,
                result_emitted=True,
                terminal=True,
            )
            return [("finish normally before the deadline and reap the process", nxt)]
        if state.elapsed_ms >= GIT_TIMEOUT_MS:
            if mutation == "timeout-no-kill":
                nxt = replace(state, stage="terminal", timed_out=True, terminal=True)
                return [("time out without killing the process group", nxt)]
            nxt = replace(
                state,
                stage="killed",
                timed_out=True,
                group_kill_sent=True,
                process_alive=False,
                child_alive=False,
            )
            return [("time out and SIGKILL the whole process group", nxt)]
        nxt = replace(state, elapsed_ms=state.elapsed_ms + 1_000)
        return [("advance the monotonic deadline clock by one second", nxt)]
    if state.stage == "killed":
        nxt = replace(state, stage="terminal", terminal=True)
        return [("reap the killed process and raise the timeout error", nxt)]
    return []


def _sandbox_successors(state: SandboxState, mutation: SandboxMutation):
    if state.kind == "path":
        return _path_successors(state, mutation)
    if state.kind == "exec":
        return _exec_successors(state, mutation)
    return _process_successors(state, mutation)


def fmt_sandbox(state: SandboxState) -> str:
    if state.kind == "path":
        return (
            f"path={state.scenario}, stage={state.stage}, rawGate={state.raw_symlink_gate}, "
            f"canonicalGate={state.canonical_gate}, gitGate={state.git_metadata_gate}, "
            f"service={state.service_constructed}, rejection={state.rejection_reason or '-'}"
        )
    if state.kind == "exec":
        return (
            f"exec={state.query_name}, stage={state.stage}, argv={list(state.argv)!r}, "
            f"env={dict(state.env)!r}, shell={state.shell_used}, repoExec={state.repo_controlled_execution_possible}"
        )
    return (
        f"process={state.scenario}, stage={state.stage}, elapsedMs={state.elapsed_ms}, "
        f"alive={state.process_alive}, child={state.child_alive}, timeout={state.timed_out}, "
        f"groupKill={state.group_kill_sent}, result={state.result_emitted}"
    )


def _path_fixture(state: SandboxState) -> PathFixture:
    return PATH_FIXTURES[state.scenario]


def traversal_or_non_direct_room_ids_never_construct_git_service(state: SandboxState) -> bool:
    if state.kind != "path":
        return True
    fixture = _path_fixture(state)
    canonical_ok = bool(fixture.canonical_parent_root) and bool(fixture.canonical_name_matches)
    if canonical_ok:
        return True
    return not state.service_constructed


def symlinked_room_directories_are_refused_at_the_first_gate(state: SandboxState) -> bool:
    if state.kind != "path":
        return True
    fixture = _path_fixture(state)
    if not fixture.raw_symlink:
        return True
    if state.stage == "start":
        return True
    return state.stage == "rejected" and state.rejection_reason == "raw-room-symlink"


def symlinked_or_non_directory_git_metadata_never_reaches_git_service(state: SandboxState) -> bool:
    if state.kind != "path":
        return True
    fixture = _path_fixture(state)
    if not (fixture.git_symlink or not fixture.git_is_dir):
        return True
    return not state.service_constructed


def git_service_is_constructed_only_for_exact_valid_direct_repositories(state: SandboxState) -> bool:
    if state.kind != "path" or not state.service_constructed:
        return True
    fixture = _path_fixture(state)
    return (
        not fixture.raw_symlink
        and bool(fixture.canonical_parent_root)
        and bool(fixture.canonical_name_matches)
        and bool(fixture.target_is_dir)
        and not fixture.git_symlink
        and bool(fixture.git_is_dir)
        and state.service_root == "/repositories/" + state.room_id
    )


def _argv_config_map(argv: tuple[str, ...]) -> dict[str, str]:
    values = {}
    for index, part in enumerate(argv[:-1]):
        if part == "-c" and "=" in argv[index + 1]:
            key, value = argv[index + 1].split("=", 1)
            values[key] = value
    return values


def git_queries_use_fixed_argv_and_disable_repo_controlled_execution(state: SandboxState) -> bool:
    if state.kind != "exec" or not state.terminal:
        return True
    if state.shell_used or not state.argv or state.argv[0] != "git":
        return False
    if state.repo_controlled_execution_possible:
        return False
    config = _argv_config_map(state.argv)
    required = {
        "core.fsmonitor": "false",
        "color.ui": "false",
        "core.untrackedcache": "false",
        "core.pager": "cat",
        "pager.status": "false",
        "pager.diff": "false",
        "pager.log": "false",
        "diff.external": "",
        "log.showSignature": "false",
    }
    if any(config.get(key) != value for key, value in required.items()):
        return False
    query_start = len(state.argv) - len(state.query_args)
    if state.argv[query_start:] != state.query_args:
        return False
    return all(index < query_start for index, part in enumerate(state.argv) if part == "-c")


def git_environment_is_noninteractive_and_config_isolated(state: SandboxState) -> bool:
    if state.kind != "exec" or not state.terminal:
        return True
    env = dict(state.env)
    return (
        env.get("GIT_TERMINAL_PROMPT") == "0"
        and env.get("GIT_PAGER") == "cat"
        and env.get("PAGER") == "cat"
        and env.get("GIT_CONFIG_NOSYSTEM") == "1"
        and env.get("GIT_CONFIG_GLOBAL") == os.devnull
    )


def timed_out_git_never_leaves_a_live_process_or_child_or_result(state: SandboxState) -> bool:
    if state.kind != "process" or not state.terminal:
        return True
    if state.process_alive or state.child_alive:
        return False
    if state.timed_out:
        return state.group_kill_sent and not state.result_emitted
    return True


def _sandbox_check(invariant: str, predicate, mutation: SandboxMutation = "none"):
    return bfs_check(
        model=SANDBOX_MODEL,
        invariant=invariant,
        initial=SANDBOX_INITIAL,
        successors=lambda state: _sandbox_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 2: streaming byte bounds, line frames, log frames, and list caps ─


@dataclass(frozen=True)
class StreamState:
    kind: str  # stream / lines / files / log
    scenario: str
    stage: str = "start"
    terminal: bool = False

    events_completed: int = 0
    stdout_total: int = 0
    stderr_total: int = 0
    stdout_kept: int = 0
    stderr_kept: int = 0
    truncated: bool = False
    group_kill_sent: bool = False
    process_alive: bool = True
    result_emitted: bool = False

    text: str = ""
    input_truncated: bool = False
    partial_tail: str = ""
    source_line_count: int = 0
    emitted_lines: tuple[str, ...] = ()
    lines_truncated: bool = False

    file_operation: str = ""
    source_entry_count: int = 0
    file_count: int = 0
    files_truncated: bool = False

    limit_raw: str = "10"
    bounded_limit: int = 0
    commits: tuple[tuple[str, str, str, str, str], ...] = ()
    incomplete_commit_emitted: bool = False
    expected_commit_count: int = -1


STDOUT_CHUNKS = (1, 1_024, 32_768, MAX_OUTPUT_BYTES - 1, MAX_OUTPUT_BYTES)
STDERR_CHUNKS = (1_024, 4_096, MAX_STDERR_BYTES, MAX_STDERR_BYTES + 1)
MAX_STREAM_EVENTS = 3


def _stream_initial_states() -> tuple[StreamState, ...]:
    return (StreamState(kind="stream", scenario="hostile-chunk-interleaving"),)


def _complete_lines_model(text: str, output_truncated: bool, mutation: StreamMutation) -> tuple[tuple[str, ...], bool]:
    lines = text.splitlines()
    if output_truncated and text and not text.endswith(("\n", "\r")) and mutation != "partial-tail-retained":
        lines = lines[:-1]
    truncated = output_truncated
    if len(lines) > MAX_LIST_ENTRIES and mutation != "list-cap-removed":
        lines = lines[:MAX_LIST_ENTRIES]
        truncated = True
    return tuple(lines), truncated


def _line_fixtures() -> tuple[StreamState, ...]:
    overcap_text = "".join(f"line-{index:04d}\n" for index in range(MAX_LIST_ENTRIES + 2))
    return (
        StreamState(
            kind="lines",
            scenario="complete-lines",
            text="alpha\nbeta\n",
            input_truncated=False,
            source_line_count=2,
        ),
        StreamState(
            kind="lines",
            scenario="truncated-partial-tail",
            text="alpha\nbeta\npartial-tail",
            input_truncated=True,
            partial_tail="partial-tail",
            source_line_count=3,
        ),
        StreamState(
            kind="lines",
            scenario="truncated-newline-tail",
            text="alpha\nbeta\n",
            input_truncated=True,
            source_line_count=2,
        ),
        StreamState(
            kind="lines",
            scenario="overcap-lines",
            text=overcap_text,
            input_truncated=False,
            source_line_count=MAX_LIST_ENTRIES + 2,
        ),
        StreamState(kind="lines", scenario="empty-output", text="", input_truncated=True, source_line_count=0),
    )


def _file_fixtures() -> tuple[StreamState, ...]:
    changes_text = "".join(f" M f{index:04d}.txt\n" for index in range(MAX_LIST_ENTRIES + 1))
    diff_text = "".join(f"M\tf{index:04d}.txt\n" for index in range(MAX_LIST_ENTRIES + 1))
    return (
        StreamState(
            kind="files",
            scenario="changes-overcap",
            file_operation="changes",
            text=changes_text,
            input_truncated=False,
            source_entry_count=MAX_LIST_ENTRIES + 1,
        ),
        StreamState(
            kind="files",
            scenario="diff-overcap",
            file_operation="diff",
            text=diff_text,
            input_truncated=False,
            source_entry_count=MAX_LIST_ENTRIES + 1,
        ),
        StreamState(
            kind="files",
            scenario="diff-byte-truncated",
            file_operation="diff",
            text="M\tcomplete.txt\n",
            input_truncated=True,
            source_entry_count=1,
        ),
    )


def _commit_fields(index: int, author: str = "author", email: str = "a@example.test", subject: str = "subject") -> tuple[str, str, str, str, str]:
    return (f"{index:040x}"[-40:], author, email, "2026-12-01T00:00:00+00:00", subject)


def _encode_log_records(records: tuple[tuple[str, str, str, str, str], ...]) -> str:
    fields: list[str] = []
    for record in records:
        fields.extend(record)
        fields.append("")
    return "\x00".join(fields)


def _log_fixtures() -> tuple[StreamState, ...]:
    valid_records = (_commit_fields(1), _commit_fields(2, author="second"))
    many_records = tuple(_commit_fields(index) for index in range(1, 56))
    overlong = (
        "h" * 40,
        "a" * (MAX_AUTHOR_CHARS + 1),
        "e" * (MAX_EMAIL_CHARS + 1),
        "2026-12-01T00:00:00+00:00",
        "s" * (MAX_SUBJECT_CHARS + 1),
    )
    empty_hash = ("", "author", "a@example.test", "2026-12-01T00:00:00+00:00", "subject")
    incomplete_text = "\x00".join(_commit_fields(9))
    mixed_text = _encode_log_records((valid_records[0],)) + "\x00" + incomplete_text
    fixtures = [
        StreamState(kind="log", scenario="valid-two-limit-10", limit_raw="10", text=_encode_log_records(valid_records), expected_commit_count=2),
        StreamState(kind="log", scenario="valid-two-limit-1", limit_raw="1", text=_encode_log_records(valid_records), expected_commit_count=1),
        StreamState(kind="log", scenario="many-limit-51", limit_raw="51", text=_encode_log_records(many_records), expected_commit_count=50),
        StreamState(kind="log", scenario="many-limit-zero", limit_raw="0", text=_encode_log_records(many_records), expected_commit_count=1),
        StreamState(kind="log", scenario="many-limit-invalid", limit_raw="bad", text=_encode_log_records(many_records), expected_commit_count=10),
        StreamState(
            kind="log",
            scenario="missing-final-terminator",
            limit_raw="10",
            text=incomplete_text,
            input_truncated=True,
            expected_commit_count=0,
        ),
        StreamState(
            kind="log",
            scenario="valid-then-incomplete-tail",
            limit_raw="10",
            text=mixed_text,
            input_truncated=True,
            expected_commit_count=1,
        ),
        StreamState(kind="log", scenario="overlong-fields", limit_raw="10", text=_encode_log_records((overlong,)), expected_commit_count=1),
        StreamState(kind="log", scenario="empty-hash", limit_raw="10", text=_encode_log_records((empty_hash,)), expected_commit_count=0),
    ]
    return tuple(fixtures)


STREAM_INITIAL = _stream_initial_states() + _line_fixtures() + _file_fixtures() + _log_fixtures()


def _apply_stdout_chunk(state: StreamState, size: int, mutation: StreamMutation) -> StreamState:
    before = state.stdout_total
    total = before + size
    if mutation == "output-cap-removed":
        return replace(
            state,
            events_completed=state.events_completed + 1,
            stdout_total=total,
            stdout_kept=state.stdout_kept + size,
        )
    keep = max(0, MAX_OUTPUT_BYTES - before)
    kept = state.stdout_kept + min(size, keep)
    if total <= MAX_OUTPUT_BYTES:
        return replace(
            state,
            events_completed=state.events_completed + 1,
            stdout_total=total,
            stdout_kept=kept,
        )
    kills = mutation != "truncation-does-not-kill"
    return replace(
        state,
        stage="terminal",
        terminal=True,
        events_completed=state.events_completed + 1,
        stdout_total=total,
        stdout_kept=kept,
        truncated=True,
        group_kill_sent=kills,
        process_alive=not kills,
        result_emitted=True,
    )


def _apply_stderr_chunk(state: StreamState, size: int, mutation: StreamMutation) -> StreamState:
    before = state.stderr_total
    total = before + size
    if mutation == "stderr-cap-removed":
        kept = state.stderr_kept + size
    else:
        keep = max(0, MAX_STDERR_BYTES - before)
        kept = state.stderr_kept + min(size, keep)
    return replace(
        state,
        events_completed=state.events_completed + 1,
        stderr_total=total,
        stderr_kept=kept,
    )


def _stream_successors(state: StreamState, mutation: StreamMutation):
    if state.terminal:
        return []
    steps = []
    if state.events_completed < MAX_STREAM_EVENTS:
        for size in STDOUT_CHUNKS:
            steps.append((f"read a {size}-byte stdout chunk", _apply_stdout_chunk(state, size, mutation)))
        for size in STDERR_CHUNKS:
            steps.append((f"read a {size}-byte stderr chunk", _apply_stderr_chunk(state, size, mutation)))
    steps.append((
        "the Git process exits and the bounded pipes close",
        replace(state, stage="terminal", terminal=True, process_alive=False, result_emitted=True),
    ))
    return steps


def _lines_successors(state: StreamState, mutation: StreamMutation):
    if state.terminal:
        return []
    lines, truncated = _complete_lines_model(state.text, state.input_truncated, mutation)
    nxt = replace(
        state,
        stage="terminal",
        terminal=True,
        emitted_lines=lines,
        lines_truncated=truncated,
    )
    return [("parse only newline-complete lines and apply the row cap", nxt)]


def _files_successors(state: StreamState, mutation: StreamMutation):
    if state.terminal:
        return []
    lines, truncated = _complete_lines_model(state.text, state.input_truncated, mutation)
    count = 0
    for line in lines:
        if state.file_operation == "changes":
            if len(line) >= 3:
                count += 1
        elif len(line.split("\t", 1)) == 2:
            count += 1
    nxt = replace(
        state,
        stage="terminal",
        terminal=True,
        emitted_lines=lines,
        file_count=count,
        files_truncated=truncated,
    )
    return [(f"parse bounded {state.file_operation} entries", nxt)]


def _bounded_log_field(value: str, limit: int, mutation: StreamMutation) -> str:
    stripped = value.rstrip(" ")
    if mutation == "log-field-caps-removed":
        return stripped
    return stripped[:limit]


def _parse_log_model(state: StreamState, mutation: StreamMutation) -> tuple[int, tuple[tuple[str, str, str, str, str], ...], bool]:
    try:
        bounded_limit = int(state.limit_raw)
    except (TypeError, ValueError):
        bounded_limit = 10
    if mutation != "log-limit-clamp-removed":
        bounded_limit = max(1, min(50, bounded_limit))
    if not state.text:
        return bounded_limit, (), False
    fields = state.text.split("\x00")
    commits = []
    index = 0
    incomplete_emitted = False
    while index + 4 < len(fields) and len(commits) < bounded_limit:
        commit_hash, author, email, date, message = fields[index:index + 5]
        has_terminator_slot = index + 5 < len(fields)
        terminator_present = has_terminator_slot and fields[index + 5] == ""
        if mutation == "partial-log-commit-retained":
            accept = bool(commit_hash)
        else:
            accept = has_terminator_slot and terminator_present and bool(commit_hash)
        if not accept:
            break
        incomplete_emitted = incomplete_emitted or not terminator_present
        commits.append(
            (
                commit_hash,
                _bounded_log_field(author, MAX_AUTHOR_CHARS, mutation),
                _bounded_log_field(email, MAX_EMAIL_CHARS, mutation),
                date,
                _bounded_log_field(message, MAX_SUBJECT_CHARS, mutation),
            )
        )
        index += 6 if has_terminator_slot else 5
    return bounded_limit, tuple(commits), incomplete_emitted


def _log_successors(state: StreamState, mutation: StreamMutation):
    if state.terminal:
        return []
    bounded_limit, commits, incomplete = _parse_log_model(state, mutation)
    nxt = replace(
        state,
        stage="terminal",
        terminal=True,
        bounded_limit=bounded_limit,
        commits=commits,
        incomplete_commit_emitted=incomplete,
    )
    return [("parse NUL-framed commits with the bounded limit", nxt)]


def _stream_machine_successors(state: StreamState, mutation: StreamMutation):
    if state.kind == "stream":
        return _stream_successors(state, mutation)
    if state.kind == "lines":
        return _lines_successors(state, mutation)
    if state.kind == "files":
        return _files_successors(state, mutation)
    return _log_successors(state, mutation)


def fmt_stream(state: StreamState) -> str:
    if state.kind == "stream":
        return (
            f"stream, events={state.events_completed}, stdout={state.stdout_kept}/{state.stdout_total}, "
            f"stderr={state.stderr_kept}/{state.stderr_total}, truncated={state.truncated}, "
            f"kill={state.group_kill_sent}, alive={state.process_alive}, terminal={state.terminal}"
        )
    if state.kind == "lines":
        return (
            f"lines={state.scenario}, emitted={len(state.emitted_lines)}/{state.source_line_count}, "
            f"inputTruncated={state.input_truncated}, linesTruncated={state.lines_truncated}"
        )
    if state.kind == "files":
        return (
            f"files={state.scenario}, operation={state.file_operation}, emitted={state.file_count}/{state.source_entry_count}, "
            f"truncated={state.files_truncated}"
        )
    max_field_lengths = tuple(
        max((len(commit[field]) for commit in state.commits), default=0)
        for field in (1, 2, 4)
    )
    return (
        f"log={state.scenario}, limit={state.limit_raw}->{state.bounded_limit}, commits={len(state.commits)}, "
        f"fieldLens(author,email,subject)={max_field_lengths}, incomplete={state.incomplete_commit_emitted}"
    )


def retained_stdout_never_exceeds_64_kib(state: StreamState) -> bool:
    return state.kind != "stream" or state.stdout_kept <= MAX_OUTPUT_BYTES


def retained_stderr_never_exceeds_8_kib(state: StreamState) -> bool:
    return state.kind != "stream" or state.stderr_kept <= MAX_STDERR_BYTES


def stdout_overflow_always_marks_truncation_and_kills_the_process_group(state: StreamState) -> bool:
    if state.kind != "stream" or state.stdout_total <= MAX_OUTPUT_BYTES:
        return True
    return state.truncated and state.group_kill_sent and not state.process_alive


def byte_truncated_output_never_emits_an_unterminated_tail_line(state: StreamState) -> bool:
    if state.kind != "lines" or not state.terminal or not state.partial_tail:
        return True
    return state.partial_tail not in state.emitted_lines


def file_lists_are_capped_at_1000_and_mark_truncation(state: StreamState) -> bool:
    if state.kind != "files" or not state.terminal:
        return True
    if state.file_count > MAX_LIST_ENTRIES:
        return False
    expected_count = min(state.source_entry_count, MAX_LIST_ENTRIES)
    if state.file_count != expected_count:
        return False
    if (state.source_entry_count > MAX_LIST_ENTRIES or state.input_truncated) and not state.files_truncated:
        return False
    return True


def git_log_limit_is_clamped_to_1_through_50_and_bounds_results(state: StreamState) -> bool:
    if state.kind != "log" or not state.terminal:
        return True
    return 1 <= state.bounded_limit <= 50 and len(state.commits) <= state.bounded_limit


def git_log_emits_only_complete_nul_framed_bounded_commits(state: StreamState) -> bool:
    if state.kind != "log" or not state.terminal:
        return True
    if state.incomplete_commit_emitted:
        return False
    if state.expected_commit_count >= 0 and len(state.commits) != state.expected_commit_count:
        return False
    for commit_hash, author, email, _date, message in state.commits:
        if not commit_hash:
            return False
        if len(author) > MAX_AUTHOR_CHARS or len(email) > MAX_EMAIL_CHARS or len(message) > MAX_SUBJECT_CHARS:
            return False
    return True


def _stream_check(invariant: str, predicate, mutation: StreamMutation = "none"):
    return bfs_check(
        model=STREAM_MODEL,
        invariant=invariant,
        initial=STREAM_INITIAL,
        successors=lambda state: _stream_machine_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 3: gateway URL sanitization and encrypted-room door gates ────────


@dataclass(frozen=True)
class UrlFixture:
    scenario: str
    raw_url: str
    secret: str = ""
    valid_public_url: bool = True
    ipv6: bool = False
    invalid_port: bool = False


URL_FIXTURES = {
    fixture.scenario: fixture
    for fixture in (
        UrlFixture("https-clean", "https://gateway.example.test:8443/a2a"),
        UrlFixture("http-clean", "http://gateway.example.test/a2a"),
        UrlFixture(
            "credentials-query-fragment",
            "https://user:wave94b-url-secret@gateway.example.test:8443/a2a?token=wave94b-url-secret#fragment-secret",
            secret="wave94b-url-secret",
        ),
        UrlFixture("postgresql-credentials", "postgresql://user:db-secret@db.example.test:5432/parlor?ssl=true", secret="db-secret", valid_public_url=False),
        UrlFixture("javascript-host", "javascript://evil.example.test/alert", valid_public_url=False),
        UrlFixture("file-host", "file://host.example.test/etc/passwd", valid_public_url=False),
        UrlFixture("schemeless", "gateway.example.test/a2a", valid_public_url=False),
        UrlFixture("empty", "", valid_public_url=False),
        UrlFixture("ipv6", "https://[2001:db8::1]:8443/a2a?token=ipv6-secret#frag", secret="ipv6-secret", ipv6=True),
        UrlFixture("ipv6-no-port", "http://[::1]/a2a", ipv6=True),
        UrlFixture("invalid-port-name", "https://gateway.example.test:bad/a2a", valid_public_url=False, invalid_port=True),
        UrlFixture("invalid-port-range", "https://gateway.example.test:99999/a2a", valid_public_url=False, invalid_port=True),
        UrlFixture("path-at-sign", "https://gateway.example.test/a2a/@agent"),
    )
}


@dataclass(frozen=True)
class GatewayState:
    kind: str  # url / health / route / budget / drawer / ime
    scenario: str
    stage: str = "start"
    terminal: bool = False

    raw_url: str = ""
    output_url: str = ""

    payload: tuple[tuple[str, str], ...] = ()

    endpoint: str = ""
    authenticated: bool = True
    role: str = "viewer"
    room_active: bool = True
    role_check_done: bool = False
    authorized: bool = False
    filesystem_touched: bool = False
    service_constructed: bool = False
    response_status: int = 0
    response_detail: str = ""
    repository_data_returned: bool = False

    check_passed: bool = False
    failure_reasons: tuple[str, ...] = ()
    first_screen_gzip: int = 0
    entry_gzip: int = 0

    captured_focus: str = ""
    close_focused: bool = False
    restore_history: tuple[str, ...] = ()
    restore_prevent_scroll: bool = False

    key: str = ""
    composing: bool = False
    key_code: int = 0
    reset_triggered: bool = False


def _safe_public_url_model(raw_url: str, mutation: GatewayMutation = "none") -> str:
    try:
        parsed = urlsplit((raw_url or "").strip())
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"} and mutation != "scheme-filter-removed":
            return ""
        if not parsed.hostname:
            return ""
        host = parsed.hostname
        if mutation != "ipv6-brackets-removed" and ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = parsed.port
    except (TypeError, ValueError):
        return ""
    if mutation == "credentials-query-fragment-retained":
        return urlunsplit((scheme, parsed.netloc, parsed.path or "", parsed.query, parsed.fragment))
    netloc = host if port is None else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parsed.path or "", "", ""))


def _url_initial_states() -> tuple[GatewayState, ...]:
    return tuple(
        GatewayState(kind="url", scenario=fixture.scenario, raw_url=fixture.raw_url)
        for fixture in URL_FIXTURES.values()
    )


def _health_initial_states() -> tuple[GatewayState, ...]:
    return (
        GatewayState(kind="health", scenario="health-credential-url", raw_url=URL_FIXTURES["credentials-query-fragment"].raw_url),
        GatewayState(kind="health", scenario="health-clean-url", raw_url=URL_FIXTURES["https-clean"].raw_url),
    )


def _route_initial_states() -> tuple[GatewayState, ...]:
    states = []
    for endpoint in ("status", "branch", "log", "diff"):
        for authenticated in (False, True):
            for role in ("none", "invalid", "viewer", "member", "owner"):
                for active in (False, True):
                    states.append(
                        GatewayState(
                            kind="route",
                            scenario=f"{endpoint}-{role}-{'active' if active else 'inactive'}-{ 'auth' if authenticated else 'anon' }",
                            endpoint=endpoint,
                            authenticated=authenticated,
                            role=role,
                            room_active=active,
                        )
                    )
    return tuple(states)


@dataclass(frozen=True)
class BudgetAsset:
    name: str
    gzip_bytes: int
    exists: bool = True


@dataclass(frozen=True)
class BudgetFixture:
    scenario: str
    html_gzip: int
    assets: tuple[BudgetAsset, ...]
    entry_asset: str = "assets/index-a.js"
    landing_js_count: int = 1
    landing_css_count: int = 1
    entry_marker: bool = False
    budget_boundary: bool = False
    budget_over: bool = False
    shape_violation: bool = False
    entry_violation: bool = False


def _asset(name: str, gzip_bytes: int, exists: bool = True) -> BudgetAsset:
    return BudgetAsset(name, gzip_bytes, exists)


BUDGET_FIXTURES = {
    fixture.scenario: fixture
    for fixture in (
        BudgetFixture(
            "valid-small",
            1_000,
            (_asset("assets/index-a.js", 5_000), _asset("assets/index-a.css", 2_000)),
        ),
        BudgetFixture(
            "boundary-100k",
            1_000,
            (_asset("assets/index-a.js", ENTRY_GZIP_BUDGET_BYTES), _asset("assets/index-a.css", 93_000)),
            budget_boundary=True,
        ),
        BudgetFixture(
            "over-100k",
            1_000,
            (_asset("assets/index-a.js", ENTRY_GZIP_BUDGET_BYTES), _asset("assets/index-a.css", 93_001)),
            budget_over=True,
        ),
        BudgetFixture(
            "direct-wasm",
            1_000,
            (_asset("assets/index-a.js", 5_000), _asset("assets/index-a.css", 2_000), _asset("assets/xmtp.wasm", 100)),
            shape_violation=True,
        ),
        BudgetFixture(
            "direct-landing",
            1_000,
            (_asset("assets/index-a.js", 5_000), _asset("assets/LandingPage-a.js", 1_000), _asset("assets/index-a.css", 2_000)),
            shape_violation=True,
        ),
        BudgetFixture(
            "missing-lazy-landing",
            1_000,
            (_asset("assets/index-a.js", 5_000), _asset("assets/index-a.css", 2_000)),
            landing_js_count=0,
            shape_violation=True,
        ),
        BudgetFixture(
            "duplicate-lazy-landing-css",
            1_000,
            (_asset("assets/index-a.js", 5_000), _asset("assets/index-a.css", 2_000)),
            landing_css_count=2,
            shape_violation=True,
        ),
        BudgetFixture(
            "missing-direct-reference",
            1_000,
            (_asset("assets/index-a.js", 5_000, exists=False), _asset("assets/index-a.css", 2_000)),
        ),
        BudgetFixture(
            "entry-over-6k",
            1_000,
            (_asset("assets/index-a.js", ENTRY_GZIP_BUDGET_BYTES + 1), _asset("assets/index-a.css", 2_000)),
            entry_violation=True,
        ),
        BudgetFixture(
            "entry-landing-marker",
            1_000,
            (_asset("assets/index-a.js", 5_000), _asset("assets/index-a.css", 2_000)),
            entry_marker=True,
            entry_violation=True,
        ),
    )
}


DRAWER_SCENARIOS = ("normal-close", "unmount-open", "disconnected-trigger", "reopen-new-trigger")


IME_FIXTURES = {
    scenario: (key, composing, key_code)
    for scenario, key, composing, key_code in (
        ("ime-composition-enter", "Enter", True, 13),
        ("ime-keycode229-enter", "Enter", False, 229),
        ("plain-enter", "Enter", False, 13),
        ("non-enter", "a", False, 65),
    )
}


def _budget_initial_states() -> tuple[GatewayState, ...]:
    return tuple(GatewayState(kind="budget", scenario=fixture.scenario) for fixture in BUDGET_FIXTURES.values())


def _drawer_initial_states() -> tuple[GatewayState, ...]:
    return tuple(GatewayState(kind="drawer", scenario=scenario) for scenario in DRAWER_SCENARIOS)


def _ime_initial_states() -> tuple[GatewayState, ...]:
    return tuple(
        GatewayState(kind="ime", scenario=scenario, key=key, composing=composing, key_code=key_code)
        for scenario, (key, composing, key_code) in IME_FIXTURES.items()
    )


GATEWAY_INITIAL = (
    _url_initial_states()
    + _health_initial_states()
    + _route_initial_states()
    + _budget_initial_states()
    + _drawer_initial_states()
    + _ime_initial_states()
)


def _url_successors(state: GatewayState, mutation: GatewayMutation):
    if state.terminal:
        return []
    nxt = replace(
        state,
        stage="terminal",
        terminal=True,
        output_url=_safe_public_url_model(state.raw_url, mutation),
    )
    return [("sanitize the configured public URL", nxt)]


def _health_successors(state: GatewayState, mutation: GatewayMutation):
    if state.terminal:
        return []
    public_url = state.raw_url if mutation == "raw-url-in-health" else _safe_public_url_model(state.raw_url, "none")
    payload = (
        ("status", "ok"),
        ("service", "Parlor"),
        ("version", "1.0.0"),
        ("a2a_protocol_version", "v1"),
        ("a2a_public_url", public_url),
        ("database_status", "error"),
        ("database_reason", "Database unavailable"),
    )
    nxt = replace(state, stage="terminal", terminal=True, payload=payload)
    return [("build health details from sanitized public metadata", nxt)]


def _route_authorized(state: GatewayState) -> bool:
    return state.authenticated and state.room_active and state.role in {"viewer", "member", "owner"}


def _route_successors(state: GatewayState, mutation: GatewayMutation):
    if state.terminal:
        return []
    if state.stage == "start":
        if not state.authenticated:
            nxt = replace(state, stage="terminal", terminal=True, response_status=401, response_detail="authentication required")
            return [("reject an unauthenticated request before room authorization", nxt)]
        if mutation == "service-before-role":
            nxt = replace(state, stage="service", filesystem_touched=True, service_constructed=True)
            return [("touch the repository path before checking room membership", nxt)]
        return [("pass authentication into the room role gate", replace(state, stage="role-check"))]

    if state.stage == "role-check":
        allowed = _route_authorized(state) or mutation == "access-gate-removed"
        if not allowed:
            nxt = replace(
                state,
                stage="terminal",
                terminal=True,
                role_check_done=True,
                authorized=False,
                response_status=403,
                response_detail="no access to this room",
            )
            return [("deny a missing inactive or invalid room role before filesystem access", nxt)]
        nxt = replace(
            state,
            stage="service",
            role_check_done=True,
            authorized=True,
            filesystem_touched=True,
            service_constructed=True,
        )
        return [("enter repository resolution only after the role gate", nxt)]

    if state.stage == "service":
        nxt = replace(state, stage="terminal", terminal=True, response_status=200, response_detail="ok", repository_data_returned=True)
        return [(f"return bounded {state.endpoint} repository metadata", nxt)]
    return []


def _evaluate_budget_fixture(fixture: BudgetFixture, mutation: GatewayMutation) -> tuple[bool, tuple[str, ...], int, int]:
    failures = []
    if not fixture.assets:
        failures.append("no direct assets")
    if mutation != "landing-shape-check-removed":
        if fixture.landing_js_count != 1:
            failures.append("landing js count is not exactly one")
        if fixture.landing_css_count != 1:
            failures.append("landing css count is not exactly one")
        for asset in fixture.assets:
            if "LandingPage-" in asset.name:
                failures.append("landing page is directly loaded")
            if asset.name.endswith(".wasm"):
                failures.append("wasm is a direct first-screen asset")
    for asset in fixture.assets:
        if not asset.exists:
            failures.append("direct asset is missing")
    entry = next((asset for asset in fixture.assets if asset.name == fixture.entry_asset), None)
    if entry is None or not entry.exists:
        failures.append("module entry is missing")
        entry_gzip = 0
    else:
        entry_gzip = entry.gzip_bytes
        if mutation != "entry-budget-and-marker-checks-removed":
            if fixture.entry_marker:
                failures.append("entry contains a landing marker")
            if entry_gzip > ENTRY_GZIP_BUDGET_BYTES:
                failures.append("entry gzip exceeds 6000 bytes")
    first_screen_gzip = fixture.html_gzip + sum(asset.gzip_bytes for asset in fixture.assets if asset.exists)
    budget = 102_000 if mutation == "first-screen-budget-raised-102k" else FIRST_SCREEN_GZIP_BUDGET_BYTES
    if first_screen_gzip > budget:
        failures.append("first-screen gzip exceeds budget")
    return not failures, tuple(failures), first_screen_gzip, entry_gzip


def _budget_successors(state: GatewayState, mutation: GatewayMutation):
    if state.terminal:
        return []
    fixture = BUDGET_FIXTURES[state.scenario]
    passed, failures, first_screen_gzip, entry_gzip = _evaluate_budget_fixture(fixture, mutation)
    nxt = replace(
        state,
        stage="terminal",
        terminal=True,
        check_passed=passed,
        failure_reasons=failures,
        first_screen_gzip=first_screen_gzip,
        entry_gzip=entry_gzip,
    )
    return [("evaluate direct first-screen chunks against gzip and lazy-shape budgets", nxt)]


def _capture_for_scenario(scenario: str, second: bool = False) -> str:
    if scenario == "reopen-new-trigger":
        return "second-trigger" if second else "first-trigger"
    return "trigger"


def _close_drawer(state: GatewayState, mutation: GatewayMutation, second: bool = False) -> GatewayState:
    connected = state.scenario != "disconnected-trigger"
    restore = mutation != "drawer-restore-focus-removed"
    restored = state.captured_focus if restore and connected and state.captured_focus else ""
    history = state.restore_history + ((restored,) if restored else ())
    is_reopening = state.scenario == "reopen-new-trigger" and not second
    return replace(
        state,
        stage="reopen" if is_reopening else "terminal",
        terminal=not is_reopening,
        captured_focus="" if restore else state.captured_focus,
        restore_history=history,
        restore_prevent_scroll=bool(restored),
    )


def _drawer_successors(state: GatewayState, mutation: GatewayMutation):
    if state.terminal:
        return []
    if state.stage == "start":
        captured = "" if mutation == "drawer-restore-focus-removed" else _capture_for_scenario(state.scenario)
        nxt = replace(state, stage="opened", captured_focus=captured, close_focused=True)
        return [("capture the opening trigger in layout effect and focus the close control after paint", nxt)]
    if state.stage == "opened":
        return [("run the open-effect cleanup when the drawer closes or unmounts", _close_drawer(state, mutation))]
    if state.stage == "reopen":
        captured = "" if mutation == "drawer-restore-focus-removed" else _capture_for_scenario(state.scenario, second=True)
        nxt = replace(state, stage="opened-second", captured_focus=captured, close_focused=True)
        return [("capture the new opening trigger after the stale reference was cleared", nxt)]
    if state.stage == "opened-second":
        return [("restore the most recent trigger when the reopened drawer closes", _close_drawer(state, mutation, second=True))]
    return []


def _ime_successors(state: GatewayState, mutation: GatewayMutation):
    if state.terminal:
        return []
    if mutation == "ime-composition-ignored":
        triggered = state.key == "Enter"
    else:
        triggered = state.key == "Enter" and not state.composing and state.key_code != 229
    nxt = replace(state, stage="terminal", terminal=True, reset_triggered=triggered)
    return [("handle the reset confirmation Enter key with the IME guard", nxt)]


def _gateway_successors(state: GatewayState, mutation: GatewayMutation):
    if state.kind == "url":
        return _url_successors(state, mutation)
    if state.kind == "health":
        return _health_successors(state, mutation)
    if state.kind == "budget":
        return _budget_successors(state, mutation)
    if state.kind == "drawer":
        return _drawer_successors(state, mutation)
    if state.kind == "ime":
        return _ime_successors(state, mutation)
    return _route_successors(state, mutation)


def fmt_gateway(state: GatewayState) -> str:
    if state.kind == "url":
        return f"url={state.scenario}, out={state.output_url!r}, terminal={state.terminal}"
    if state.kind == "health":
        return f"health={state.scenario}, payload={dict(state.payload)!r}"
    if state.kind == "budget":
        return (
            f"budget={state.scenario}, passed={state.check_passed}, first={state.first_screen_gzip}, "
            f"entry={state.entry_gzip}, failures={state.failure_reasons!r}"
        )
    if state.kind == "drawer":
        return (
            f"drawer={state.scenario}, stage={state.stage}, captured={state.captured_focus!r}, "
            f"closeFocused={state.close_focused}, restores={state.restore_history!r}, prevent={state.restore_prevent_scroll}"
        )
    if state.kind == "ime":
        return (
            f"ime={state.scenario}, key={state.key}, composing={state.composing}, keyCode={state.key_code}, "
            f"reset={state.reset_triggered}"
        )
    return (
        f"route={state.endpoint}, stage={state.stage}, auth={state.authenticated}, role={state.role}, "
        f"active={state.room_active}, roleGate={state.role_check_done}, fs={state.filesystem_touched}, "
        f"service={state.service_constructed}, status={state.response_status}"
    )


def _url_fixture(state: GatewayState) -> UrlFixture:
    return URL_FIXTURES[state.scenario]


def non_http_or_https_public_urls_are_always_empty(state: GatewayState) -> bool:
    if state.kind != "url" or not state.terminal:
        return True
    try:
        scheme = urlsplit((state.raw_url or "").strip()).scheme.lower()
    except (TypeError, ValueError):
        scheme = ""
    if scheme in {"http", "https"}:
        return True
    return state.output_url == ""


def public_url_never_contains_credentials_query_or_fragment_material(state: GatewayState) -> bool:
    if state.kind != "url" or not state.terminal or not state.output_url:
        return True
    try:
        parsed = urlsplit(state.output_url)
    except ValueError:
        return False
    fixture = _url_fixture(state)
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        return False
    if fixture.secret and fixture.secret in state.output_url:
        return False
    return True


def public_url_hosts_ipv6_and_ports_are_exact_or_fail_closed(state: GatewayState) -> bool:
    if state.kind != "url" or not state.terminal:
        return True
    fixture = _url_fixture(state)
    if fixture.invalid_port:
        return state.output_url == ""
    if fixture.ipv6 and state.output_url:
        netloc = urlsplit(state.output_url).netloc
        if not netloc.startswith("["):
            return False
    if fixture.valid_public_url and not fixture.invalid_port and state.raw_url.strip():
        return bool(state.output_url)
    return True


def health_details_never_expose_raw_url_secrets_or_diagnostic_material(state: GatewayState) -> bool:
    if state.kind != "health" or not state.terminal:
        return True
    payload = dict(state.payload)
    serialized = "\n".join(f"{key}={value}" for key, value in state.payload)
    if "wave94b-url-secret" in serialized or "fragment-secret" in serialized or "diagnostic" in serialized:
        return False
    return payload.get("a2a_public_url") == _safe_public_url_model(state.raw_url, "none")


def repository_filesystem_and_service_never_run_before_the_role_gate(state: GatewayState) -> bool:
    if state.kind != "route":
        return True
    if state.filesystem_touched or state.service_constructed:
        return state.role_check_done and state.authorized
    return True


def inactive_or_unauthorized_rooms_never_reveal_repository_metadata(state: GatewayState) -> bool:
    if state.kind != "route" or not state.terminal:
        return True
    if _route_authorized(state):
        return True
    return (
        state.response_status in {401, 403}
        and not state.filesystem_touched
        and not state.service_constructed
        and not state.repository_data_returned
        and state.response_detail in {"authentication required", "no access to this room"}
    )


def first_screen_gzip_never_exceeds_100k_and_the_exact_boundary_passes(state: GatewayState) -> bool:
    if state.kind != "budget" or not state.terminal:
        return True
    fixture = BUDGET_FIXTURES[state.scenario]
    if fixture.budget_over:
        return not state.check_passed
    if fixture.budget_boundary:
        return state.check_passed and state.first_screen_gzip == FIRST_SCREEN_GZIP_BUDGET_BYTES
    return state.first_screen_gzip <= FIRST_SCREEN_GZIP_BUDGET_BYTES or not state.check_passed


def first_screen_assets_keep_landing_lazy_and_never_load_wasm_directly(state: GatewayState) -> bool:
    if state.kind != "budget" or not state.terminal:
        return True
    fixture = BUDGET_FIXTURES[state.scenario]
    if fixture.shape_violation:
        return not state.check_passed
    if state.scenario in {"valid-small", "boundary-100k"}:
        return state.check_passed
    return True


def entry_chunk_never_exceeds_6k_or_contains_landing_markers(state: GatewayState) -> bool:
    if state.kind != "budget" or not state.terminal:
        return True
    fixture = BUDGET_FIXTURES[state.scenario]
    if fixture.entry_violation:
        return not state.check_passed
    if state.scenario == "boundary-100k":
        return state.check_passed and state.entry_gzip == ENTRY_GZIP_BUDGET_BYTES
    return True


def drawer_close_focuses_close_control_and_restores_only_the_connected_captured_trigger(state: GatewayState) -> bool:
    if state.kind != "drawer" or not state.terminal:
        return True
    if not state.close_focused or state.captured_focus:
        return False
    if state.scenario in {"normal-close", "unmount-open"}:
        return state.restore_history == ("trigger",) and state.restore_prevent_scroll
    if state.scenario == "disconnected-trigger":
        return state.restore_history == () and not state.restore_prevent_scroll
    return state.restore_history == ("first-trigger", "second-trigger") and state.restore_prevent_scroll


def ime_composition_enter_never_triggers_destructive_reset(state: GatewayState) -> bool:
    if state.kind != "ime" or not state.terminal:
        return True
    if state.key != "Enter":
        return not state.reset_triggered
    if state.composing or state.key_code == 229:
        return not state.reset_triggered
    return state.reset_triggered


def _gateway_check(invariant: str, predicate, mutation: GatewayMutation = "none"):
    return bfs_check(
        model=GATEWAY_MODEL,
        invariant=invariant,
        initial=GATEWAY_INITIAL,
        successors=lambda state: _gateway_successors(state, mutation),
        holds=predicate,
    )


# ── Check registry ───────────────────────────────────────────────────────────


SANDBOX_SPECS = (
    ("traversal or non-direct room ids never construct GitService", traversal_or_non_direct_room_ids_never_construct_git_service),
    ("symlinked room directories are refused at the first gate", symlinked_room_directories_are_refused_at_the_first_gate),
    ("symlinked or non-directory .git metadata never reaches GitService", symlinked_or_non_directory_git_metadata_never_reaches_git_service),
    ("GitService is constructed only for exact valid direct repositories", git_service_is_constructed_only_for_exact_valid_direct_repositories),
    ("read-only Git queries use fixed argv and disable repository-controlled execution", git_queries_use_fixed_argv_and_disable_repo_controlled_execution),
    ("Git environments are noninteractive and isolated from system and global config", git_environment_is_noninteractive_and_config_isolated),
    ("timed-out Git never leaves a live process child or result", timed_out_git_never_leaves_a_live_process_or_child_or_result),
)

STREAM_SPECS = (
    ("retained Git stdout never exceeds 64 KiB", retained_stdout_never_exceeds_64_kib),
    ("retained Git stderr never exceeds 8 KiB", retained_stderr_never_exceeds_8_kib),
    ("stdout overflow always marks truncation and kills the process group", stdout_overflow_always_marks_truncation_and_kills_the_process_group),
    ("byte-truncated output never emits an unterminated tail line", byte_truncated_output_never_emits_an_unterminated_tail_line),
    ("changes and diff file lists are capped at 1000 and mark truncation", file_lists_are_capped_at_1000_and_mark_truncation),
    ("git log limit is clamped to 1 through 50 and bounds results", git_log_limit_is_clamped_to_1_through_50_and_bounds_results),
    ("git log emits only complete NUL-framed bounded commits", git_log_emits_only_complete_nul_framed_bounded_commits),
)

GATEWAY_SPECS = (
    ("non-HTTP or HTTPS public URLs are always empty", non_http_or_https_public_urls_are_always_empty),
    ("public URLs never contain credentials query or fragment material", public_url_never_contains_credentials_query_or_fragment_material),
    ("public URL hosts IPv6 and ports are exact or fail closed", public_url_hosts_ipv6_and_ports_are_exact_or_fail_closed),
    ("health details never expose raw URL secrets or diagnostic material", health_details_never_expose_raw_url_secrets_or_diagnostic_material),
    ("repository filesystem and service never run before the role gate", repository_filesystem_and_service_never_run_before_the_role_gate),
    ("inactive or unauthorized rooms never reveal repository metadata", inactive_or_unauthorized_rooms_never_reveal_repository_metadata),
    ("first-screen gzip never exceeds 100 KB and the exact boundary passes", first_screen_gzip_never_exceeds_100k_and_the_exact_boundary_passes),
    ("first-screen assets keep Landing lazy and never load WASM directly", first_screen_assets_keep_landing_lazy_and_never_load_wasm_directly),
    ("entry chunks never exceed 6 KB or contain landing markers", entry_chunk_never_exceeds_6k_or_contains_landing_markers),
    ("drawer focus enters close and restores only the captured connected trigger", drawer_close_focuses_close_control_and_restores_only_the_connected_captured_trigger),
    ("IME composition Enter never triggers destructive reset", ime_composition_enter_never_triggers_destructive_reset),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_sandbox_check(name, predicate), fmt_sandbox, "proved") for name, predicate in SANDBOX_SPECS]
        checks.extend((_stream_check(name, predicate), fmt_stream, "proved") for name, predicate in STREAM_SPECS)
        checks.extend((_gateway_check(name, predicate), fmt_gateway, "proved") for name, predicate in GATEWAY_SPECS)
        return checks

    sandbox_variants = (
        (
            "raw-symlink-check-removed",
            "mutation removing raw_target.is_symlink lets a symlinked room pass the first boundary",
            symlinked_room_directories_are_refused_at_the_first_gate,
        ),
        (
            "canonical-direct-check-removed",
            "mutation removing canonical direct-child validation lets a traversal room construct GitService",
            traversal_or_non_direct_room_ids_never_construct_git_service,
        ),
        (
            "git-symlink-check-removed",
            "mutation removing the .git symlink check reaches GitService through symlinked metadata",
            symlinked_or_non_directory_git_metadata_never_reaches_git_service,
        ),
        (
            "git-dir-required-removed",
            "mutation removing the .git directory requirement reaches GitService through file metadata",
            symlinked_or_non_directory_git_metadata_never_reaches_git_service,
        ),
        (
            "fsmonitor-override-removed",
            "mutation removing core.fsmonitor=false re-enables a repository-controlled fsmonitor command",
            git_queries_use_fixed_argv_and_disable_repo_controlled_execution,
        ),
        (
            "diff-external-override-removed",
            "mutation removing diff.external= re-enables a repository-controlled external diff command",
            git_queries_use_fixed_argv_and_disable_repo_controlled_execution,
        ),
        (
            "terminal-prompt-enabled",
            "mutation enabling GIT_TERMINAL_PROMPT allows an interactive credential prompt",
            git_environment_is_noninteractive_and_config_isolated,
        ),
        (
            "timeout-no-kill",
            "mutation omitting process-group kill leaves a timed-out child alive",
            timed_out_git_never_leaves_a_live_process_or_child_or_result,
        ),
    )
    stream_variants = (
        (
            "output-cap-removed",
            "mutation removing the 64 KiB stdout cap retains unbounded output",
            retained_stdout_never_exceeds_64_kib,
        ),
        (
            "stderr-cap-removed",
            "mutation removing the 8 KiB stderr cap retains unbounded diagnostics",
            retained_stderr_never_exceeds_8_kib,
        ),
        (
            "truncation-does-not-kill",
            "mutation omitting the overflow kill leaves the producing Git process alive",
            stdout_overflow_always_marks_truncation_and_kills_the_process_group,
        ),
        (
            "partial-tail-retained",
            "mutation retaining a byte-truncated tail emits an incomplete line",
            byte_truncated_output_never_emits_an_unterminated_tail_line,
        ),
        (
            "list-cap-removed",
            "mutation removing the 1000-row cap emits more than 1000 files",
            file_lists_are_capped_at_1000_and_mark_truncation,
        ),
        (
            "log-limit-clamp-removed",
            "mutation removing the 1..50 log clamp accepts a 51-commit limit",
            git_log_limit_is_clamped_to_1_through_50_and_bounds_results,
        ),
        (
            "partial-log-commit-retained",
            "mutation retaining a commit without its NUL terminator emits incomplete metadata",
            git_log_emits_only_complete_nul_framed_bounded_commits,
        ),
        (
            "log-field-caps-removed",
            "mutation removing field caps emits overlong author email or subject metadata",
            git_log_emits_only_complete_nul_framed_bounded_commits,
        ),
    )
    gateway_variants = (
        (
            "scheme-filter-removed",
            "mutation removing the HTTP scheme filter emits a postgresql URL",
            non_http_or_https_public_urls_are_always_empty,
        ),
        (
            "credentials-query-fragment-retained",
            "mutation retaining userinfo query and fragment leaks the configured secret",
            public_url_never_contains_credentials_query_or_fragment_material,
        ),
        (
            "ipv6-brackets-removed",
            "mutation removing IPv6 brackets emits an ambiguous hostport",
            public_url_hosts_ipv6_and_ports_are_exact_or_fail_closed,
        ),
        (
            "raw-url-in-health",
            "mutation putting the raw configured URL in health details leaks credentials",
            health_details_never_expose_raw_url_secrets_or_diagnostic_material,
        ),
        (
            "service-before-role",
            "mutation resolving the repository before require_role touches the filesystem unauthorized",
            repository_filesystem_and_service_never_run_before_the_role_gate,
        ),
        (
            "access-gate-removed",
            "mutation bypassing require_role returns repository metadata to a nonmember",
            inactive_or_unauthorized_rooms_never_reveal_repository_metadata,
        ),
        (
            "first-screen-budget-raised-102k",
            "mutation restoring the 102 KB budget accepts 100001 first-screen gzip bytes",
            first_screen_gzip_never_exceeds_100k_and_the_exact_boundary_passes,
        ),
        (
            "landing-shape-check-removed",
            "mutation removing lazy Landing and WASM shape checks accepts a direct WASM asset",
            first_screen_assets_keep_landing_lazy_and_never_load_wasm_directly,
        ),
        (
            "entry-budget-and-marker-checks-removed",
            "mutation removing entry budget and marker checks accepts an over-6 KB entry",
            entry_chunk_never_exceeds_6k_or_contains_landing_markers,
        ),
        (
            "drawer-restore-focus-removed",
            "mutation removing useRestoreFocus never returns focus to the opening trigger",
            drawer_close_focuses_close_control_and_restores_only_the_connected_captured_trigger,
        ),
        (
            "ime-composition-ignored",
            "mutation ignoring isComposing triggers destructive reset from an IME Enter",
            ime_composition_enter_never_triggers_destructive_reset,
        ),
    )

    checks = []
    for mutation, invariant, predicate in sandbox_variants:
        checks.append((_sandbox_check(invariant, predicate, mutation), fmt_sandbox, "counterexample"))
    for mutation, invariant, predicate in stream_variants:
        checks.append((_stream_check(invariant, predicate, mutation), fmt_stream, "counterexample"))
    for mutation, invariant, predicate in gateway_variants:
        checks.append((_gateway_check(invariant, predicate, mutation), fmt_gateway, "counterexample"))
    return checks
