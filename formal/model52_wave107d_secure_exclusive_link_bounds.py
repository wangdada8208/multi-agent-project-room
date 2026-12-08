"""Model 52 — Wave 107D secure exclusive hardlink cleanup and rollback bounds.

Grounding in Wave 107D (PR #331) on origin/main:

- ``workers/xmtp-member/src/secureFile.ts`` captures the temporary file's
  ``dev``/``ino`` with ``lstat`` before exclusive hardlink publication.
- ``EEXIST`` is normalized to ``command_failed`` and never overwrites the
  existing destination.
- After a successful link, temporary-file removal retries at most three times
  with 25 ms then 50 ms backoff.  If cleanup still fails, the code lstats the
  published destination and removes it only when both ``dev`` and ``ino`` still
  equal the captured temporary identity.  A replaced foreign destination is never
  removed.  Cleanup failure is always a failed ``command_failed`` publication,
  and the outer write path best-effort removes the temporary copy instead of
  returning success with two secret copies.

Finite scope: filesystem operations are represented at successful ordering
boundaries and selected failure outcomes.  Random temporary names, exact inode
numbers, and asynchronous OS scheduling are equality labels.  The model covers
the Wave 107D cleanup/rollback boundary; model49 retains the older successful
exclusive publication, permission, and partial-write proofs.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SECURE_LINK_MODEL = "wave107d-secure-exclusive-link-dev-ino-rollback-cleanup-boundary"

SecureLinkMutation = Literal[
    "none",
    "cleanup-failure-returned-success",
    "rollback-without-ino-check",
    "rollback-without-dev-check",
    "cleanup-retry-unbounded",
    "eexist-overwrites",
    "postlink-stat-used",
]

MAX_CLEANUP_ATTEMPTS = 3


# case -> (destination exists, cleanup outcome, post-link replacement shape)
SECURE_LINK_CASES = {
    "absent-clean-first": (False, "success-first", "none"),
    "absent-clean-third": (False, "success-third", "none"),
    "absent-cleanup-fails-same": (False, "permanent-fail", "same"),
    "absent-cleanup-fails-replaced-ino": (False, "permanent-fail", "replaced-ino"),
    "absent-cleanup-fails-replaced-dev": (False, "permanent-fail", "replaced-dev"),
    "existing-eexist": (True, "not-applicable", "none"),
}


@dataclass(frozen=True)
class SecureLinkState:
    case: str
    stage: str = "lstat-temp"  # lstat-temp / link / cleanup / terminal
    terminal: bool = False
    succeeded: bool = False
    failed: bool = False
    reason: str = ""
    requested_content: str = "new-secret"
    original_content: str = "original-secret"
    tmp_dev: str = "dev-tmp"
    tmp_ino: str = "ino-tmp"
    captured_before_link: bool = False
    target_present: bool = False
    target_dev: str = ""
    target_ino: str = ""
    target_content: str = ""
    tmp_present: bool = True
    published: bool = False
    overwrite_occurred: bool = False
    cleanup_attempts: int = 0
    cleanup_backoffs_ms: tuple[int, ...] = ()
    cleanup_succeeded: bool = False
    cleanup_failed_permanently: bool = False
    dev_compared: bool = False
    ino_compared: bool = False
    comparison_used_captured_identity: bool = False
    rollback_attempted: bool = False
    foreign_target_removed: bool = False
    outer_tmp_cleanup: bool = False
    dir_synced: bool = False
    events: tuple[str, ...] = ()


SECURE_LINK_INITIAL = tuple(
    SecureLinkState(
        case,
        target_present=exists,
        target_dev="dev-original" if exists else "",
        target_ino="ino-original" if exists else "",
        target_content="original-secret" if exists else "",
    )
    for case, (exists, _cleanup, _replacement) in SECURE_LINK_CASES.items()
)


def _finish(state: SecureLinkState, **updates) -> SecureLinkState:
    return replace(state, stage="terminal", terminal=True, **updates)


def secure_link_steps(state: SecureLinkState, mutation: SecureLinkMutation) -> Iterable[tuple[str, SecureLinkState]]:
    if state.terminal:
        return
    dest_exists, cleanup_outcome, replacement = SECURE_LINK_CASES[state.case]

    if state.stage == "lstat-temp":
        capture_now = mutation != "postlink-stat-used"
        yield "capture the temporary file dev and inode identity before attempting publication", replace(
            state,
            stage="link",
            captured_before_link=capture_now,
            events=state.events + (("lstat-tmp-before-link" if capture_now else "mutation-defer-tmp-stat"),),
        )
        return

    if state.stage == "link":
        events = state.events
        captured_before_link = state.captured_before_link
        if mutation == "postlink-stat-used":
            events = events + ("lstat-tmp-after-link",)
            captured_before_link = False
        if dest_exists:
            if mutation == "eexist-overwrites":
                yield "mutation: EEXIST is treated as permission to replace the existing destination", _finish(
                    state,
                    succeeded=True,
                    target_present=True,
                    target_dev=state.tmp_dev,
                    target_ino=state.tmp_ino,
                    target_content=state.requested_content,
                    published=True,
                    overwrite_occurred=True,
                    tmp_present=False,
                    dir_synced=True,
                    events=events + ("mutation-overwrite-existing",),
                    captured_before_link=captured_before_link,
                )
                return
            yield "hardlink publication fails closed on EEXIST and the outer path removes the unpublished temporary file", _finish(
                state,
                failed=True,
                reason="command_failed",
                tmp_present=False,
                outer_tmp_cleanup=True,
                events=events + ("link-EEXIST", "normalize-command-failed", "outer-rm-temp"),
                captured_before_link=captured_before_link,
            )
            return
        yield "hardlink publication atomically exposes the fully written temporary inode at the destination", replace(
            state,
            stage="cleanup",
            target_present=True,
            target_dev=state.tmp_dev,
            target_ino=state.tmp_ino,
            target_content=state.requested_content,
            published=True,
            events=events + ("link-temp-to-destination",),
            captured_before_link=captured_before_link,
        )
        return

    if state.stage == "cleanup":
        if cleanup_outcome == "success-first":
            attempts = 1
            backoffs: tuple[int, ...] = ()
            cleanup_success = True
        elif cleanup_outcome == "success-third":
            attempts = 3
            backoffs = (25, 50)
            cleanup_success = True
        else:
            attempts = 4 if mutation == "cleanup-retry-unbounded" else 3
            backoffs = (25, 50, 75) if mutation == "cleanup-retry-unbounded" else (25, 50)
            cleanup_success = False

        if cleanup_success:
            yield "temporary cleanup succeeds within the bounded retry loop and publication completes with a directory fsync", _finish(
                state,
                succeeded=True,
                cleanup_attempts=attempts,
                cleanup_backoffs_ms=backoffs,
                cleanup_succeeded=True,
                tmp_present=False,
                dir_synced=True,
                events=state.events + ("rm-temp", "directory-fsync"),
            )
            return

        if mutation == "cleanup-failure-returned-success":
            yield "mutation: permanent temporary cleanup failure is reported as a successful publication", _finish(
                state,
                succeeded=True,
                cleanup_attempts=attempts,
                cleanup_backoffs_ms=backoffs,
                cleanup_failed_permanently=True,
                tmp_present=True,
                dir_synced=True,
                events=state.events + ("cleanup-failed", "mutation-return-success", "directory-fsync"),
            )
            return

        # Permanent cleanup failure: compare the published destination with the
        # pre-link temporary identity before deciding whether rollback is safe.
        if replacement == "same":
            target_dev = state.tmp_dev
            target_ino = state.tmp_ino
        elif replacement == "replaced-ino":
            target_dev = state.tmp_dev
            target_ino = "ino-foreign"
        else:
            target_dev = "dev-foreign"
            target_ino = state.tmp_ino

        check_dev = mutation != "rollback-without-dev-check"
        check_ino = mutation != "rollback-without-ino-check"
        dev_equal = target_dev == state.tmp_dev
        ino_equal = target_ino == state.tmp_ino
        considered_same = (dev_equal or not check_dev) and (ino_equal or not check_ino)
        rollback = considered_same
        foreign_removed = rollback and not (dev_equal and ino_equal)
        final_target_present = not rollback
        final_dev = target_dev if final_target_present else ""
        final_ino = target_ino if final_target_present else ""
        final_content = state.requested_content if final_target_present else ""
        compare_events = []
        if check_dev:
            compare_events.append("compare-captured-dev")
        if check_ino:
            compare_events.append("compare-captured-ino")
        yield "failed cleanup compares captured dev and inode then rolls back only the same published object", _finish(
            state,
            failed=True,
            reason="command_failed",
            cleanup_attempts=attempts,
            cleanup_backoffs_ms=backoffs,
            cleanup_failed_permanently=True,
            dev_compared=check_dev,
            ino_compared=check_ino,
            comparison_used_captured_identity=state.captured_before_link,
            rollback_attempted=rollback,
            foreign_target_removed=foreign_removed,
            target_present=final_target_present,
            target_dev=final_dev,
            target_ino=final_ino,
            target_content=final_content,
            tmp_present=False,
            outer_tmp_cleanup=True,
            events=state.events + ("cleanup-failed-after-retries", "lstat-published", *compare_events, "rollback-published" if rollback else "preserve-replaced-destination", "outer-rm-temp", "throw-command-failed"),
        )


def successful_exclusive_writes_publish_once_and_leave_no_temporary_copy(state: SecureLinkState) -> bool:
    if not state.terminal or not state.succeeded:
        return True
    return (
        state.published
        and state.target_present
        and state.target_content == state.requested_content
        and state.target_dev == state.tmp_dev
        and state.target_ino == state.tmp_ino
        and not state.tmp_present
        and state.cleanup_succeeded
        and state.dir_synced
        and not state.overwrite_occurred
    )


def existing_destinations_fail_closed_without_overwrite_or_content_change(state: SecureLinkState) -> bool:
    if not state.terminal:
        return True
    dest_exists, _cleanup, _replacement = SECURE_LINK_CASES[state.case]
    if not dest_exists:
        return True
    return (
        state.failed
        and state.reason == "command_failed"
        and not state.succeeded
        and not state.overwrite_occurred
        and state.target_present
        and state.target_dev == "dev-original"
        and state.target_ino == "ino-original"
        and state.target_content == state.original_content
        and not state.tmp_present
    )


def permanent_cleanup_failure_never_returns_success_or_leaves_a_temporary_secret_copy(state: SecureLinkState) -> bool:
    if not state.terminal:
        return True
    _dest_exists, cleanup_outcome, _replacement = SECURE_LINK_CASES[state.case]
    if cleanup_outcome != "permanent-fail":
        return True
    return state.failed and state.reason == "command_failed" and not state.succeeded and not state.tmp_present and state.outer_tmp_cleanup


def rollback_removes_only_the_same_dev_ino_object_and_never_a_replaced_foreign_destination(state: SecureLinkState) -> bool:
    if not state.terminal:
        return True
    _dest_exists, cleanup_outcome, replacement = SECURE_LINK_CASES[state.case]
    if cleanup_outcome != "permanent-fail":
        return not state.foreign_target_removed
    if replacement == "same":
        return state.rollback_attempted and not state.target_present and not state.foreign_target_removed
    return not state.rollback_attempted and state.target_present and not state.foreign_target_removed


def cleanup_retry_shape_is_at_most_three_attempts_with_25_then_50ms_backoff(state: SecureLinkState) -> bool:
    if not state.terminal or state.cleanup_attempts == 0:
        return True
    if state.cleanup_attempts > MAX_CLEANUP_ATTEMPTS:
        return False
    expected_prefix = (25, 50)[: max(0, state.cleanup_attempts - 1)]
    return state.cleanup_backoffs_ms == expected_prefix


def rollback_identity_is_captured_before_publication_and_used_as_dev_and_ino(state: SecureLinkState) -> bool:
    if not state.terminal:
        return True
    if "lstat-tmp-before-link" not in state.events:
        return False
    before_index = state.events.index("lstat-tmp-before-link")
    publish_index = state.events.index("link-temp-to-destination") if "link-temp-to-destination" in state.events else len(state.events)
    if before_index >= publish_index:
        return False
    _dest_exists, cleanup_outcome, _replacement = SECURE_LINK_CASES[state.case]
    if cleanup_outcome != "permanent-fail":
        return True
    return state.dev_compared and state.ino_compared and state.comparison_used_captured_identity


def fmt_secure_link(state: SecureLinkState) -> str:
    return (
        f"securelink[{state.case}, ok={state.succeeded}, failed={state.reason or '-'}, attempts={state.cleanup_attempts}, "
        f"target={state.target_dev}/{state.target_ino}, tmp={state.tmp_present}, rollback={state.rollback_attempted}, foreignrm={state.foreign_target_removed}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _secure_link_check(invariant: str, predicate, mutation: SecureLinkMutation = "none"):
    return bfs_check(
        model=SECURE_LINK_MODEL if mutation == "none" else f"{SECURE_LINK_MODEL}/{mutation}",
        invariant=invariant,
        initial=SECURE_LINK_INITIAL,
        successors=lambda state: secure_link_steps(state, mutation),
        holds=predicate,
    )


SECURE_LINK_SPECS = (
    ("successful exclusive writes publish once and leave no temporary copy", successful_exclusive_writes_publish_once_and_leave_no_temporary_copy),
    ("existing destinations fail closed without overwrite or content change", existing_destinations_fail_closed_without_overwrite_or_content_change),
    ("permanent cleanup failure never returns success or leaves a temporary secret copy", permanent_cleanup_failure_never_returns_success_or_leaves_a_temporary_secret_copy),
    ("rollback removes only the same dev inode object and never a replaced foreign destination", rollback_removes_only_the_same_dev_ino_object_and_never_a_replaced_foreign_destination),
    ("cleanup retry shape is at most three attempts with 25 then 50ms backoff", cleanup_retry_shape_is_at_most_three_attempts_with_25_then_50ms_backoff),
    ("rollback identity is captured before publication and used as dev and inode", rollback_identity_is_captured_before_publication_and_used_as_dev_and_ino),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_secure_link_check(name, predicate), fmt_secure_link, "proved") for name, predicate in SECURE_LINK_SPECS]

    variants = (
        ("cleanup-failure-returned-success", "mutation returning success after cleanup failure leaves a temporary secret copy", permanent_cleanup_failure_never_returns_success_or_leaves_a_temporary_secret_copy),
        ("rollback-without-ino-check", "mutation omitting the inode check deletes an inode-replaced foreign destination", rollback_removes_only_the_same_dev_ino_object_and_never_a_replaced_foreign_destination),
        ("rollback-without-dev-check", "mutation omitting the device check deletes a device-replaced foreign destination", rollback_removes_only_the_same_dev_ino_object_and_never_a_replaced_foreign_destination),
        ("cleanup-retry-unbounded", "mutation exceeding the cleanup retry shape violates the bounded backoff boundary", cleanup_retry_shape_is_at_most_three_attempts_with_25_then_50ms_backoff),
        ("eexist-overwrites", "mutation overwriting on EEXIST destroys the original exclusive destination", existing_destinations_fail_closed_without_overwrite_or_content_change),
        ("postlink-stat-used", "mutation capturing identity after publication breaks the rollback ordering boundary", rollback_identity_is_captured_before_publication_and_used_as_dev_and_ino),
    )
    return [(_secure_link_check(invariant, predicate, mutation), fmt_secure_link, "counterexample") for mutation, invariant, predicate in variants]
