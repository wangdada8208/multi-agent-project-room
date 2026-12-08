"""Model 53 — Wave 108D pairing-env single-handle no-follow read boundary.

Grounding in Wave 108D (PR #334) on origin/main:

- ``workers/xmtp-member/src/pairingCredentials.ts`` opens the pairing env file
  exactly once with ``O_RDONLY | O_NOFOLLOW``.
- Only ``ENOENT`` becomes the cold-start ``null`` result.  ``ELOOP``, insecure
  permissions, and non-regular objects remain errors.
- ``handle.stat()`` validates the already-opened inode as a regular file with no
  group/other permission bits.  ``handle.readFile()`` consumes bytes from that
  same handle.  ``finally`` closes the handle on success and validation errors.

The adversarial path replacement in this model is the TOCTOU boundary: after a
successful open, replacing the directory entry with a symlink cannot alter the
inode used by the real ``handle.stat``/``handle.readFile`` sequence.  Mutations
that revalidate or reread by path model the rejected ``lstat``-then-``readFile``
shape.  FIFO open blocking is outside this safety model, as in earlier secure
file models; once an open completes, type validation ordering is exact.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ENV_MODEL = "wave108d-pairing-env-single-handle-nofollow-toctou-boundary"

EnvMutation = Literal[
    "none",
    "nofollow-omitted",
    "eloop-as-enoent",
    "mode-check-removed",
    "isfile-check-removed",
    "stat-path-reopens",
    "read-reopens-path",
    "close-omitted",
]

# case -> initial object kind.  The swap-race case starts as a private regular
# file and lets the adversary replace the path with a symlink after open.
ENV_CASES = {
    "missing": "missing",
    "initial-symlink": "symlink",
    "private-regular-no-swap": "regular-private",
    "private-regular-swap-race": "regular-private-swaprace",
    "open-permission-regular": "regular-open-mode",
    "fifo": "fifo",
}

OBJECT_KIND = {
    "original": "regular-private",
    "attack": "symlink-target",
}


@dataclass(frozen=True)
class EnvState:
    case: str
    stage: str = "entry"  # entry / opened / validated / terminal
    terminal: bool = False
    path_replaced: bool = False
    path_is_attacker_symlink: bool = False
    opened_inode: str = ""  # none / original / attack
    validated_inode: str = ""
    read_inode: str = ""
    handle_open: bool = False
    handle_closed: bool = False
    stat_performed: bool = False
    stat_used_handle: bool = False
    read_performed: bool = False
    read_used_handle: bool = False
    outcome: str = ""  # null / text / error
    error: str = ""
    content_origin: str = ""
    events: tuple[str, ...] = ()


ENV_INITIAL = tuple(EnvState(case) for case in ENV_CASES)


def _object_for_case(state: EnvState, inode: str) -> str:
    if inode == "attack":
        return "symlink-target"
    kind = ENV_CASES[state.case]
    if kind == "regular-private-swaprace":
        return "regular-private"
    return kind


def _finish(state: EnvState, outcome: str, error: str, events: tuple[str, ...], mutation: EnvMutation, **updates) -> EnvState:
    close = state.handle_open and mutation != "close-omitted"
    if close:
        events = events + ("close-handle",)
    elif state.handle_open:
        events = events + ("mutation-close-omitted",)
    return replace(
        state,
        stage="terminal",
        terminal=True,
        outcome=outcome,
        error=error,
        handle_open=state.handle_open and not close,
        handle_closed=state.handle_closed or close,
        events=events,
        **updates,
    )


def env_steps(state: EnvState, mutation: EnvMutation) -> Iterable[tuple[str, EnvState]]:
    if state.terminal:
        return
    object_kind = ENV_CASES[state.case]

    if state.stage == "entry":
        if object_kind == "missing":
            yield "ENOENT from the single open is the only cold-start null result", _finish(
                state,
                "null",
                "",
                state.events + ("open-env-file", "errno-ENOENT", "return-null"),
                mutation,
            )
            return
        if object_kind == "symlink":
            if mutation == "nofollow-omitted":
                yield "mutation: omitting O_NOFOLLOW follows the initial symlink to attacker-controlled content", replace(
                    state,
                    stage="opened",
                    opened_inode="attack",
                    handle_open=True,
                    events=state.events + ("open-env-file", "mutation-follows-symlink"),
                )
                return
            if mutation == "eloop-as-enoent":
                yield "mutation: ELOOP is misclassified as ENOENT and becomes null", _finish(
                    state,
                    "null",
                    "",
                    state.events + ("open-env-file", "errno-ELOOP", "mutation-eloop-as-enoent", "return-null"),
                    mutation,
                )
                return
            yield "O_NOFOLLOW makes the initial symlink fail with ELOOP before stat or read", _finish(
                state,
                "error",
                "symlink-refused",
                state.events + ("open-env-file", "errno-ELOOP", "throw-symlink-refusal"),
                mutation,
            )
            return
        yield "open the pairing env file once with O_RDONLY and O_NOFOLLOW", replace(
            state,
            stage="opened",
            opened_inode="original",
            handle_open=True,
            events=state.events + ("open-env-file", "open-original-inode"),
        )
        return

    if state.stage == "opened":
        if object_kind == "regular-private-swaprace" and not state.path_replaced:
            yield "adversary replaces the directory entry with a symlink after the real open", replace(
                state,
                path_replaced=True,
                path_is_attacker_symlink=True,
                events=state.events + ("adversary-replace-path-with-symlink",),
            )
        observed_inode = state.opened_inode
        stat_used_handle = True
        stat_event = "handle.stat-same-opened-inode"
        if mutation == "stat-path-reopens":
            observed_inode = "attack" if state.path_replaced else state.opened_inode
            stat_used_handle = False
            stat_event = "mutation-lstat-path-after-possible-replacement"
        observed_kind = _object_for_case(state, observed_inode)
        insecure_mode = observed_kind == "regular-open-mode"
        nonregular = observed_kind in {"fifo", "symlink-target"} if mutation == "stat-path-reopens" else observed_kind == "fifo"
        if nonregular and mutation != "isfile-check-removed":
            yield "fstat rejects a non-regular opened object before any content read", _finish(
                state,
                "error",
                "not-regular-refused",
                state.events + (stat_event, "throw-not-regular"),
                mutation,
                validated_inode=observed_inode,
                stat_performed=True,
                stat_used_handle=stat_used_handle,
            )
            return
        if insecure_mode and mutation != "mode-check-removed":
            yield "fstat rejects any group or other permission bit before any content read", _finish(
                state,
                "error",
                "insecure-mode-refused",
                state.events + (stat_event, "throw-insecure-pairing-file"),
                mutation,
                validated_inode=observed_inode,
                stat_performed=True,
                stat_used_handle=stat_used_handle,
            )
            return
        yield "validate the opened inode as a private regular file with handle.stat", replace(
            state,
            stage="validated",
            validated_inode=observed_inode,
            stat_performed=True,
            stat_used_handle=stat_used_handle,
            events=state.events + (stat_event, "private-regular-validation-passed"),
        )
        return

    if state.stage == "validated":
        if object_kind == "regular-private-swaprace" and not state.path_replaced:
            yield "adversary replaces the directory entry with a symlink after validation", replace(
                state,
                path_replaced=True,
                path_is_attacker_symlink=True,
                events=state.events + ("adversary-replace-path-with-symlink",),
            )
        read_inode = state.opened_inode
        read_used_handle = True
        read_event = "handle.readFile-same-opened-inode"
        if mutation == "read-reopens-path" and state.path_replaced:
            read_inode = "attack"
            read_used_handle = False
            read_event = "mutation-readFile-path-after-replacement"
        elif mutation == "read-reopens-path":
            read_used_handle = False
            read_event = "mutation-readFile-path-unreplaced"
        content_origin = read_inode
        yield "read env bytes only after the same-handle private regular validation", _finish(
            state,
            "text",
            "",
            state.events + (read_event, "return-env-contents"),
            mutation,
            read_inode=read_inode,
            read_performed=True,
            read_used_handle=read_used_handle,
            content_origin=content_origin,
        )
        return


def pairing_env_content_comes_only_from_a_validated_private_regular_original_inode(state: EnvState) -> bool:
    if not state.terminal or state.outcome != "text":
        return True
    kind = _object_for_case(state, state.read_inode)
    return state.read_inode == "original" and state.content_origin == "original" and kind == "regular-private"


def initial_pairing_env_symlink_is_never_followed_read_or_silently_missing(state: EnvState) -> bool:
    if not state.terminal or ENV_CASES[state.case] != "symlink":
        return True
    return state.outcome == "error" and state.error == "symlink-refused" and not state.read_performed and state.content_origin == ""


def post_open_pairing_env_path_replacement_cannot_change_the_validated_or_read_inode(state: EnvState) -> bool:
    if not state.terminal or not state.path_replaced:
        return True
    return state.validated_inode in {"", "original"} and state.read_inode in {"", "original"} and state.content_origin in {"", "original"}


def every_opened_pairing_env_handle_is_closed_in_success_and_error_terminal_states(state: EnvState) -> bool:
    if not state.terminal or not state.opened_inode:
        return True
    return state.handle_closed and not state.handle_open


def pairing_env_stat_precedes_read_and_both_use_the_same_open_handle(state: EnvState) -> bool:
    if not state.terminal or state.outcome != "text":
        return True
    try:
        stat_index = next(i for i, event in enumerate(state.events) if event.startswith("handle.stat"))
        read_index = next(i for i, event in enumerate(state.events) if event.startswith("handle.readFile"))
    except StopIteration:
        return False
    path_events = [event for event in state.events if "lstat-path" in event or "readFile-path" in event]
    return state.stat_performed and state.read_performed and state.stat_used_handle and state.read_used_handle and stat_index < read_index and not path_events


def only_enoent_returns_null_for_pairing_env_reads(state: EnvState) -> bool:
    if not state.terminal:
        return True
    kind = ENV_CASES[state.case]
    if kind == "missing":
        return state.outcome == "null"
    return state.outcome != "null"


def fmt_env(state: EnvState) -> str:
    return (
        f"pairing-env[{state.case}/{state.stage}, opened={state.opened_inode}, validated={state.validated_inode}, "
        f"read={state.read_inode}, replaced={state.path_replaced}, outcome={state.outcome}]"
    )


def _env_check(invariant: str, predicate, mutation: EnvMutation = "none"):
    return bfs_check(
        model=ENV_MODEL if mutation == "none" else f"{ENV_MODEL}/{mutation}",
        invariant=invariant,
        initial=ENV_INITIAL,
        successors=lambda state: env_steps(state, mutation),
        holds=predicate,
    )


ENV_SPECS = (
    ("pairing env content comes only from a validated private regular original inode", pairing_env_content_comes_only_from_a_validated_private_regular_original_inode),
    ("initial pairing env symlink is never followed read or silently missing", initial_pairing_env_symlink_is_never_followed_read_or_silently_missing),
    ("post-open pairing env path replacement cannot change the validated or read inode", post_open_pairing_env_path_replacement_cannot_change_the_validated_or_read_inode),
    ("every opened pairing env handle is closed in success and error terminal states", every_opened_pairing_env_handle_is_closed_in_success_and_error_terminal_states),
    ("pairing env stat precedes read and both use the same open handle", pairing_env_stat_precedes_read_and_both_use_the_same_open_handle),
    ("only ENOENT returns null for pairing env reads", only_enoent_returns_null_for_pairing_env_reads),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_env_check(name, predicate), fmt_env, "proved") for name, predicate in ENV_SPECS]

    variants = (
        ("nofollow-omitted", "mutation omitting O_NOFOLLOW follows the initial symlink", initial_pairing_env_symlink_is_never_followed_read_or_silently_missing),
        ("eloop-as-enoent", "mutation mapping ELOOP to ENOENT hides a symlink as a cold start", initial_pairing_env_symlink_is_never_followed_read_or_silently_missing),
        ("mode-check-removed", "mutation removing the mode check reads a group or world readable env file", pairing_env_content_comes_only_from_a_validated_private_regular_original_inode),
        ("isfile-check-removed", "mutation removing the regular-file check reads a non-regular object", pairing_env_content_comes_only_from_a_validated_private_regular_original_inode),
        ("stat-path-reopens", "mutation revalidating by path reopens the TOCTOU window", post_open_pairing_env_path_replacement_cannot_change_the_validated_or_read_inode),
        ("read-reopens-path", "mutation rereading by path consumes attacker replacement content", post_open_pairing_env_path_replacement_cannot_change_the_validated_or_read_inode),
        ("close-omitted", "mutation omitting finally close leaks the env file handle", every_opened_pairing_env_handle_is_closed_in_success_and_error_terminal_states),
    )
    return [(_env_check(invariant, predicate, mutation), fmt_env, "counterexample") for mutation, invariant, predicate in variants]
