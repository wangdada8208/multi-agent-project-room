"""Model 52 — Wave 107D personal-agent config path and parent-directory bounds.

Grounding in Wave 107D (PR #331) on origin/main:

- ``workers/xmtp-member/src/configWrite/atomic.ts`` now validates the immediate
  parent with ``lstat`` before validating the target.  A symlink or non-directory
  parent is rejected before the editor or any write.  For an absent target it
  creates a missing parent only when needed and validates the parent again before
  the temporary-file write.
- ``assertNoSymlinkWithin`` rejects targets outside the whitelisted home root and
  rejects every existing symlink or non-directory ancestor inside that root.
- ``workers/xmtp-member/src/helper/agentIntegrations.ts`` treats any unsafe or
  unreadable configured state as not configured.  Install and remove resolve the
  whitelisted target and assert the ancestor boundary before atomic editing.
- Error reasons crossing the config-write boundary remain the closed
  ``config_*`` vocabulary rather than raw filesystem detail.

Finite scope: ancestor races after validation are represented only at the exact
re-validation points present in the code.  Content transformation for JSON,
YAML, and TOML is outside this boundary model; model49 already covers the older
target regularity, backup, permission, and atomic rename invariants.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

PATH_MODEL = "wave107d-personal-config-whitelist-ancestor-symlink-boundary"
ATOMIC_PARENT_MODEL = "wave107d-atomic-config-parent-revalidation-write-boundary"
INTEGRATION_MODEL = "wave107d-agent-integration-configured-failclosed-path-boundary"

PathMutation = Literal["none", "outside-root-accepted", "ancestor-symlink-followed", "nondirectory-parent-accepted"]
AtomicParentMutation = Literal[
    "none",
    "parent-before-skipped",
    "parent-after-skipped",
    "editor-before-validation",
    "raw-os-error-exposed",
]
IntegrationMutation = Literal["none", "configured-trusts-symlink", "write-skips-ancestor-assert"]

MAX_CONFIG_BYTES = 1024 * 1024


# ── Machine 1: whitelisted path and ancestor validation ─────────────────

# case -> (target relation to home root, hostile ancestor kind)
PATH_CASES = {
    "inside-clean-nested": ("inside", "clean"),
    "inside-missing-parent": ("inside", "missing"),
    "direct-child": ("inside", "none"),
    "outside-sibling": ("outside", "clean"),
    "root-itself": ("root", "clean"),
    "symlink-parent": ("inside", "symlink"),
    "file-parent": ("inside", "file"),
    "deeper-symlink-parent": ("inside", "deep-symlink"),
}


@dataclass(frozen=True)
class ConfigPathState:
    case: str
    stage: str = "scan"  # scan / terminal
    terminal: bool = False
    accepted: bool = False
    rejected: bool = False
    reason: str = ""
    target_accessed: bool = False


PATH_INITIAL = tuple(ConfigPathState(case) for case in PATH_CASES)


def config_path_steps(state: ConfigPathState, mutation: PathMutation) -> Iterable[tuple[str, ConfigPathState]]:
    if state.terminal:
        return
    relation, ancestor = PATH_CASES[state.case]
    if relation in {"outside", "root"}:
        accepted = mutation == "outside-root-accepted"
        reason = "" if accepted else "unsafe_config_path"
    elif ancestor in {"symlink", "deep-symlink"}:
        accepted = mutation == "ancestor-symlink-followed"
        reason = "" if accepted else "config_symlink_rejected"
    elif ancestor == "file":
        accepted = mutation == "nondirectory-parent-accepted"
        reason = "" if accepted else "config_parent_invalid"
    else:
        accepted = True
        reason = ""
    yield "resolve the config path inside home and lstat every existing ancestor before trusting it", replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=accepted,
        rejected=not accepted,
        reason=reason,
        target_accessed=False,
    )


def config_paths_outside_home_or_at_root_are_rejected_before_access(state: ConfigPathState) -> bool:
    if not state.terminal:
        return True
    relation, _ancestor = PATH_CASES[state.case]
    if relation not in {"outside", "root"}:
        return True
    return state.rejected and state.reason == "unsafe_config_path" and not state.accepted and not state.target_accessed


def symlink_or_nondirectory_config_ancestors_are_rejected_before_access(state: ConfigPathState) -> bool:
    if not state.terminal:
        return True
    _relation, ancestor = PATH_CASES[state.case]
    if ancestor in {"symlink", "deep-symlink"}:
        return state.rejected and state.reason == "config_symlink_rejected" and not state.accepted and not state.target_accessed
    if ancestor == "file":
        return state.rejected and state.reason == "config_parent_invalid" and not state.accepted and not state.target_accessed
    return True


def clean_missing_or_direct_config_ancestors_remain_accepted(state: ConfigPathState) -> bool:
    if not state.terminal:
        return True
    relation, ancestor = PATH_CASES[state.case]
    if relation != "inside" or ancestor not in {"clean", "missing", "none"}:
        return True
    return state.accepted and not state.rejected


def fmt_config_path(state: ConfigPathState) -> str:
    return f"cfgpath[{state.case}, accepted={state.accepted}, reason={state.reason or '-'}, accessed={state.target_accessed}]"


# ── Machine 2: atomic edit parent validation and write ordering ─────────

# case -> (target exists, parent before, parent after, editor action, output bytes)
ATOMIC_PARENT_CASES = {
    "existing-valid-write": (True, "valid", "valid", "write", 128),
    "absent-missing-parent-write": (False, "missing", "valid", "write", 128),
    "absent-parent-race-symlink": (False, "missing", "symlink", "write", 128),
    "symlink-parent-existing": (True, "symlink", "symlink", "write", 128),
    "file-parent-existing": (True, "file", "file", "write", 128),
    "oversize-output-valid-parent": (True, "valid", "valid", "write", MAX_CONFIG_BYTES + 1),
    "noop-valid-parent": (True, "valid", "valid", "noop", 128),
}

CLOSED_CONFIG_REASONS = {
    "config_symlink_rejected",
    "config_parent_invalid",
    "config_too_large",
    "config_write_failed",
    "config_stat_failed",
}


@dataclass(frozen=True)
class AtomicParentState:
    case: str
    stage: str = "start"  # start / parent-before / target / editor / prepare-parent / write / terminal
    terminal: bool = False
    succeeded: bool = False
    rejected: bool = False
    reason: str = ""
    editor_ran: bool = False
    target_mutated: bool = False
    write_started: bool = False
    parent_before_checked: bool = False
    parent_after_checked: bool = False
    target_validated: bool = False
    output_size_checked: bool = False
    mkdir_attempted: bool = False
    temp_atomic_used: bool = False
    dir_synced: bool = False
    events: tuple[str, ...] = ()


ATOMIC_PARENT_INITIAL = tuple(AtomicParentState(case) for case in ATOMIC_PARENT_CASES)


def _atomic_finish(state: AtomicParentState, **updates) -> AtomicParentState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _atomic_reject(state: AtomicParentState, reason: str, events: tuple[str, ...], **updates) -> AtomicParentState:
    return _atomic_finish(state, rejected=True, reason=reason, events=events, **updates)


def atomic_parent_steps(state: AtomicParentState, mutation: AtomicParentMutation) -> Iterable[tuple[str, AtomicParentState]]:
    if state.terminal:
        return
    target_exists, parent_before, parent_after, editor_action, output_size = ATOMIC_PARENT_CASES[state.case]

    if state.stage == "start":
        if mutation == "editor-before-validation":
            yield "mutation: the editor runs before parent and target validation", replace(
                state,
                stage="parent-before",
                editor_ran=True,
                events=state.events + ("editor-ran",),
            )
        else:
            yield "enter the atomic edit boundary", replace(state, stage="parent-before")
        return

    if state.stage == "parent-before":
        hostile = parent_before in {"symlink", "file"}
        events = state.events + ("parent-before-lstat",)
        if hostile and mutation != "parent-before-skipped":
            reason = "config_symlink_rejected" if parent_before == "symlink" else "config_parent_invalid"
            yield "the immediate parent is rejected before target validation editing or writing", _atomic_reject(
                state,
                reason,
                events + ("reject-before-editor",),
                parent_before_checked=True,
            )
            return
        yield "the immediate parent passes the first lstat boundary", replace(
            state,
            stage="target",
            parent_before_checked=True,
            events=events + ("parent-before-pass",),
        )
        return

    if state.stage == "target":
        yield "the config target is validated before the editor decides whether a write is needed", replace(
            state,
            stage="editor",
            target_validated=True,
            events=state.events + ("validate-target",),
        )
        return

    if state.stage == "editor":
        events = state.events if state.editor_ran else state.events + ("editor-ran",)
        if editor_action == "noop":
            yield "a noop editor decision returns without parent creation or target mutation", _atomic_finish(
                state,
                succeeded=True,
                editor_ran=True,
                events=events + ("noop-no-write",),
            )
            return
        if output_size > MAX_CONFIG_BYTES:
            yield "an oversized replacement is rejected before parent creation or any write", _atomic_reject(
                state,
                "config_too_large",
                events + ("output-size-checked", "reject-before-parent-write"),
                editor_ran=True,
                output_size_checked=True,
            )
            return
        yield "the bounded replacement survives validation and reaches parent preparation", replace(
            state,
            stage="prepare-parent",
            editor_ran=True,
            output_size_checked=True,
            events=events + ("output-size-checked",),
        )
        return

    if state.stage == "prepare-parent":
        events = state.events
        mkdir_attempted = state.mkdir_attempted
        if not target_exists:
            if parent_before == "missing":
                events = events + ("mkdir-parent-0700",)
                mkdir_attempted = True
            hostile_after = parent_after in {"symlink", "file"}
            if hostile_after and mutation != "parent-after-skipped":
                reason = "config_symlink_rejected" if parent_after == "symlink" else "config_parent_invalid"
                yield "the post-create parent revalidation rejects a swapped hostile parent before writing", _atomic_reject(
                    state,
                    reason,
                    events + ("parent-after-lstat", "reject-before-temp-write"),
                    mkdir_attempted=mkdir_attempted,
                )
                return
            yield "the parent is revalidated after creation and before opening the temporary file", replace(
                state,
                stage="write",
                parent_after_checked=True,
                mkdir_attempted=mkdir_attempted,
                events=events + ("parent-after-lstat", "parent-after-pass"),
            )
            return
        yield "an existing target needs no parent creation before replacement", replace(
            state,
            stage="write",
            events=events + ("existing-target-no-mkdir",),
        )
        return

    if mutation == "raw-os-error-exposed":
        yield "mutation: a raw filesystem errno escapes instead of the closed config error vocabulary", _atomic_reject(
            state,
            "EINVAL",
            state.events + ("write-temp-wx-0600", "mutation-raw-error"),
            write_started=True,
            temp_atomic_used=True,
        )
        return
    yield "the replacement is written through the same-directory temporary fsync rename and directory fsync", _atomic_finish(
        state,
        succeeded=True,
        target_mutated=True,
        write_started=True,
        temp_atomic_used=True,
        dir_synced=True,
        events=state.events + ("write-temp-wx-0600", "fsync-close-temp", "rename-temp-over-config", "fsync-parent-dir"),
    )


def hostile_immediate_parents_stop_before_editor_and_target_mutation(state: AtomicParentState) -> bool:
    if not state.terminal:
        return True
    _target_exists, parent_before, _parent_after, _editor, _size = ATOMIC_PARENT_CASES[state.case]
    if parent_before not in {"symlink", "file"}:
        return True
    expected = "config_symlink_rejected" if parent_before == "symlink" else "config_parent_invalid"
    return state.rejected and state.reason == expected and not state.editor_ran and not state.target_mutated and not state.write_started


def absent_config_parents_are_created_then_revalidated_before_any_write(state: AtomicParentState) -> bool:
    if not state.terminal:
        return True
    target_exists, parent_before, parent_after, editor_action, _size = ATOMIC_PARENT_CASES[state.case]
    if target_exists or editor_action != "write":
        return True
    if parent_after in {"symlink", "file"}:
        return state.rejected and not state.target_mutated and not state.write_started
    if not state.target_mutated:
        return True
    if not state.parent_after_checked:
        return False
    if parent_before == "missing" and not state.mkdir_attempted:
        return False
    try:
        after_index = state.events.index("parent-after-pass")
        write_index = state.events.index("write-temp-wx-0600")
    except ValueError:
        return False
    if after_index >= write_index:
        return False
    if parent_before == "missing":
        try:
            return state.events.index("mkdir-parent-0700") < after_index
        except ValueError:
            return False
    return True


def accepted_config_writes_follow_validation_size_and_atomic_order(state: AtomicParentState) -> bool:
    if not state.terminal or not state.target_mutated:
        return True
    required = (
        state.parent_before_checked
        and state.target_validated
        and state.editor_ran
        and state.output_size_checked
        and state.temp_atomic_used
        and state.dir_synced
    )
    if not required:
        return False
    order = ["parent-before-pass", "validate-target", "editor-ran", "output-size-checked", "write-temp-wx-0600", "fsync-close-temp", "rename-temp-over-config", "fsync-parent-dir"]
    try:
        positions = [state.events.index(name) for name in order]
    except ValueError:
        return False
    return positions == sorted(positions)


def config_write_rejections_use_closed_error_vocabulary(state: AtomicParentState) -> bool:
    if not state.terminal or not state.rejected:
        return True
    return state.reason in CLOSED_CONFIG_REASONS


def fmt_atomic_parent(state: AtomicParentState) -> str:
    return (
        f"atomicparent[{state.case}/{state.stage}, ok={state.succeeded}, rejected={state.reason or '-'}, "
        f"editor={state.editor_ran}, write={state.write_started}, mutated={state.target_mutated}]"
    )


# ── Machine 3: agent integration configured and write path gating ───────

# case -> (operation, parent kind, managed marker present)
INTEGRATION_CASES = {
    "list-clean-configured": ("list", "clean", True),
    "list-symlink-parent": ("list", "symlink", True),
    "install-clean": ("install", "clean", False),
    "install-symlink-parent": ("install", "symlink", False),
    "remove-symlink-parent": ("remove", "symlink", True),
}


@dataclass(frozen=True)
class IntegrationState:
    case: str
    stage: str = "resolve"  # resolve / terminal
    terminal: bool = False
    integration_configured: bool = False
    trusted_config_read: bool = False
    write_reached: bool = False
    rejected: bool = False
    reason: str = ""
    whitelist_resolved: bool = False
    ancestor_asserted: bool = False
    error_collapsed_to_not_configured: bool = False


INTEGRATION_INITIAL = tuple(IntegrationState(case) for case in INTEGRATION_CASES)


def integration_steps(state: IntegrationState, mutation: IntegrationMutation) -> Iterable[tuple[str, IntegrationState]]:
    if state.terminal:
        return
    operation, parent, managed = INTEGRATION_CASES[state.case]
    path_safe = parent == "clean"
    trust_symlink = mutation == "configured-trusts-symlink"
    skip_write_assert = mutation == "write-skips-ancestor-assert"

    if operation == "list":
        trusted = path_safe or trust_symlink
        configured = managed and trusted
        yield "configured state reads only a whitelisted non-symlink config path and collapses unsafe reads to false", replace(
            state,
            stage="terminal",
            terminal=True,
            integration_configured=configured,
            trusted_config_read=trusted,
            whitelist_resolved=True,
            ancestor_asserted=path_safe or not trusted,
            error_collapsed_to_not_configured=not configured,
        )
        return

    write_allowed = path_safe or skip_write_assert
    yield "install or remove resolves the whitelisted target and asserts ancestors before atomic editing", replace(
        state,
        stage="terminal",
        terminal=True,
        write_reached=write_allowed,
        rejected=not write_allowed,
        reason="" if write_allowed else "config_symlink_rejected",
        whitelist_resolved=True,
        ancestor_asserted=not skip_write_assert,
    )


def symlinked_personal_agent_config_is_never_trusted_as_configured(state: IntegrationState) -> bool:
    if not state.terminal:
        return True
    operation, parent, _managed = INTEGRATION_CASES[state.case]
    if operation != "list" or parent != "symlink":
        return True
    return not state.integration_configured and not state.trusted_config_read and state.error_collapsed_to_not_configured


def integration_writes_assert_the_whitelisted_ancestor_path_before_atomic_edit(state: IntegrationState) -> bool:
    if not state.terminal:
        return True
    operation, parent, _managed = INTEGRATION_CASES[state.case]
    if operation not in {"install", "remove"}:
        return True
    if parent == "symlink":
        return state.rejected and not state.write_reached and state.ancestor_asserted
    return state.write_reached and state.whitelist_resolved and state.ancestor_asserted


def fmt_integration(state: IntegrationState) -> str:
    return (
        f"integration[{state.case}, configured={state.integration_configured}, read={state.trusted_config_read}, "
        f"write={state.write_reached}, rejected={state.reason or '-'}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _path_check(invariant: str, predicate, mutation: PathMutation = "none"):
    return bfs_check(
        model=PATH_MODEL if mutation == "none" else f"{PATH_MODEL}/{mutation}",
        invariant=invariant,
        initial=PATH_INITIAL,
        successors=lambda state: config_path_steps(state, mutation),
        holds=predicate,
    )


def _atomic_parent_check(invariant: str, predicate, mutation: AtomicParentMutation = "none"):
    return bfs_check(
        model=ATOMIC_PARENT_MODEL if mutation == "none" else f"{ATOMIC_PARENT_MODEL}/{mutation}",
        invariant=invariant,
        initial=ATOMIC_PARENT_INITIAL,
        successors=lambda state: atomic_parent_steps(state, mutation),
        holds=predicate,
    )


def _integration_check(invariant: str, predicate, mutation: IntegrationMutation = "none"):
    return bfs_check(
        model=INTEGRATION_MODEL if mutation == "none" else f"{INTEGRATION_MODEL}/{mutation}",
        invariant=invariant,
        initial=INTEGRATION_INITIAL,
        successors=lambda state: integration_steps(state, mutation),
        holds=predicate,
    )


PATH_SPECS = (
    ("config paths outside home or at root are rejected before access", config_paths_outside_home_or_at_root_are_rejected_before_access),
    ("symlink or nondirectory config ancestors are rejected before access", symlink_or_nondirectory_config_ancestors_are_rejected_before_access),
    ("clean missing or direct config ancestors remain accepted", clean_missing_or_direct_config_ancestors_remain_accepted),
)

ATOMIC_PARENT_SPECS = (
    ("hostile immediate parents stop before editor and target mutation", hostile_immediate_parents_stop_before_editor_and_target_mutation),
    ("absent config parents are created then revalidated before any write", absent_config_parents_are_created_then_revalidated_before_any_write),
    ("accepted config writes follow validation size and atomic order", accepted_config_writes_follow_validation_size_and_atomic_order),
    ("config write rejections use closed error vocabulary", config_write_rejections_use_closed_error_vocabulary),
)

INTEGRATION_SPECS = (
    ("symlinked personal agent config is never trusted as configured", symlinked_personal_agent_config_is_never_trusted_as_configured),
    ("integration writes assert the whitelisted ancestor path before atomic edit", integration_writes_assert_the_whitelisted_ancestor_path_before_atomic_edit),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_path_check(name, predicate), fmt_config_path, "proved") for name, predicate in PATH_SPECS]
        checks.extend((_atomic_parent_check(name, predicate), fmt_atomic_parent, "proved") for name, predicate in ATOMIC_PARENT_SPECS)
        checks.extend((_integration_check(name, predicate), fmt_integration, "proved") for name, predicate in INTEGRATION_SPECS)
        return checks

    path_variants = (
        ("outside-root-accepted", "mutation accepting outside-root config paths breaks the whitelist boundary", config_paths_outside_home_or_at_root_are_rejected_before_access),
        ("ancestor-symlink-followed", "mutation following a symlinked ancestor breaks the no-symlink boundary", symlink_or_nondirectory_config_ancestors_are_rejected_before_access),
        ("nondirectory-parent-accepted", "mutation accepting a file as a parent breaks parent validation", symlink_or_nondirectory_config_ancestors_are_rejected_before_access),
    )
    atomic_variants = (
        ("parent-before-skipped", "mutation skipping the first parent lstat writes through a hostile parent", hostile_immediate_parents_stop_before_editor_and_target_mutation),
        ("parent-after-skipped", "mutation skipping parent revalidation writes through a swapped parent", absent_config_parents_are_created_then_revalidated_before_any_write),
        ("editor-before-validation", "mutation running the editor before validation breaks boundary ordering", accepted_config_writes_follow_validation_size_and_atomic_order),
        ("raw-os-error-exposed", "mutation exposing raw filesystem errors breaks the closed config error vocabulary", config_write_rejections_use_closed_error_vocabulary),
    )
    integration_variants = (
        ("configured-trusts-symlink", "mutation trusting a symlinked config path fabricates configured state", symlinked_personal_agent_config_is_never_trusted_as_configured),
        ("write-skips-ancestor-assert", "mutation skipping the ancestor assert reaches a symlinked config write", integration_writes_assert_the_whitelisted_ancestor_path_before_atomic_edit),
    )

    checks = []
    for mutation, invariant, predicate in path_variants:
        checks.append((_path_check(invariant, predicate, mutation), fmt_config_path, "counterexample"))
    for mutation, invariant, predicate in atomic_variants:
        checks.append((_atomic_parent_check(invariant, predicate, mutation), fmt_atomic_parent, "counterexample"))
    for mutation, invariant, predicate in integration_variants:
        checks.append((_integration_check(invariant, predicate, mutation), fmt_integration, "counterexample"))
    return checks
