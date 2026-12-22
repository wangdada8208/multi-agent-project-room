"""Model 58 — Wave 110B credential-row and session-revocation boundaries.

Grounding in Wave 110B on origin/main:

- ``backend/app/auth/routes.py`` uses ``SELECT ... WITH FOR UPDATE`` on the
  user row before password verification in both login and password rotation.
  The row lock is held through the login commit, so a password rotation cannot
  commit between verification and token issuance.
- ``change-password`` verifies the current password inside that same critical
  section, invokes ``revoke_other_sessions`` before rotating the hash, commits,
  and invokes it again after the commit before reporting success.
- ``backend/app/core/security.py`` fail-closes session-index write failures,
  malformed/non-finite timestamps, malformed revoke-before records, and shared
  store outages; repeated revoke-before cutoffs strictly increase and retained
  revoke state has a bounded TTL.

Finite scope: password hashes are represented by generations, token times by
small integers, and Redis payloads by immutable tuples.  The model keeps the
production ordering and failure topology exact while making the two-actor
interleaving small enough for exhaustive BFS.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

AUTH_MODEL = "wave110b-auth-credential-row-lock-login-rotation-boundary"
SESSION_MODEL = "wave110b-session-index-revoke-before-failclosed-ttl-boundary"

# ── Machine 1: login/password-rotation row-lock race ──────────────────────

AuthMutation = Literal[
    "none",
    "overlap-lock",
    "verify-outside-lock",
    "skip-pre-revoke",
    "issue-wrong-password",
]

AUTH_SCENARIOS = ("correct-login-race", "wrong-login-race")


@dataclass(frozen=True)
class AuthRaceState:
    scenario: str
    terminal: bool = False
    clock: int = 0
    password_gen: int = 0
    rotation_time: int | None = None
    lock_holders: tuple[str, ...] = ()
    pc_login: str = "waiting"
    pc_change: str = "waiting"
    login_verified_gen: int | None = None
    login_result: str = ""
    change_result: str = ""
    verify_outside_lock: bool = False
    tokens: tuple[tuple[str, int, int], ...] = ()
    events: tuple[str, ...] = ()


AUTH_INITIAL = tuple(AuthRaceState(scenario) for scenario in AUTH_SCENARIOS)


def _with_pc(state: AuthRaceState, actor: str, pc: str, **updates) -> AuthRaceState:
    if actor == "login":
        return replace(state, pc_login=pc, **updates)
    return replace(state, pc_change=pc, **updates)


def _pc(state: AuthRaceState, actor: str) -> str:
    return state.pc_login if actor == "login" else state.pc_change


def _acquire(state: AuthRaceState, actor: str, mutation: AuthMutation) -> Iterable[tuple[str, AuthRaceState]]:
    if state.lock_holders and mutation != "overlap-lock":
        return
    holders = tuple(sorted(state.lock_holders + (actor,)))
    yield f"{actor} acquires the user credential row lock", _with_pc(
        state,
        actor,
        "locked",
        lock_holders=holders,
        events=state.events + (f"row-lock-acquire:{actor}",),
    )


def _release(state: AuthRaceState, actor: str, pc: str, event: str) -> AuthRaceState:
    return _with_pc(
        state,
        actor,
        pc,
        lock_holders=tuple(holder for holder in state.lock_holders if holder != actor),
        events=state.events + (event,),
    )


def _login_steps(state: AuthRaceState, mutation: AuthMutation) -> Iterable[tuple[str, AuthRaceState]]:
    pc = state.pc_login
    correct_password = state.scenario == "correct-login-race"
    if pc == "waiting":
        if mutation == "verify-outside-lock":
            verified = correct_password
            yield "mutation: login verifies the password before taking the row lock", replace(
                state,
                pc_login="verified" if verified else "failed",
                login_verified_gen=state.password_gen,
                login_result="verified" if verified else "failed",
                verify_outside_lock=True,
                events=state.events + (f"mutation-verify-outside-lock:gen{state.password_gen}",),
            )
            return
        yield from _acquire(state, "login", mutation)
        return

    if pc == "locked":
        verified = correct_password
        yield "login verifies the submitted password against the row hash inside the row lock", replace(
            state,
            pc_login="verified" if verified else "failed",
            login_verified_gen=state.password_gen,
            login_result="verified" if verified else "failed",
            events=state.events + (f"login-verify:gen{state.password_gen}:{'ok' if verified else 'bad'}",),
        )
        return

    if pc == "verified":
        clock = state.clock + 1
        yield "login issues its access token before committing and releasing the credential row", replace(
            state,
            pc_login="issued",
            clock=clock,
            tokens=state.tokens + (("login", state.login_verified_gen if state.login_verified_gen is not None else -1, clock),),
            events=state.events + (f"token-issue:gen{state.login_verified_gen}",),
        )
        return

    if pc == "issued":
        yield "login commits last-seen and releases the credential row lock", _release(
            state,
            "login",
            "done",
            "login-commit-row-lock-release",
        )
        return

    if pc == "failed":
        if mutation == "issue-wrong-password":
            clock = state.clock + 1
            yield "mutation: a rejected password still receives an access token", replace(
                state,
                pc_login="done",
                clock=clock,
                lock_holders=tuple(holder for holder in state.lock_holders if holder != "login"),
                tokens=state.tokens + (("wrong-password", state.login_verified_gen if state.login_verified_gen is not None else -1, clock),),
                events=state.events + ("mutation-token-after-bad-password", "login-commit-row-lock-release"),
            )
            return
        yield "failed login commits no token and releases the credential row lock", _release(
            state,
            "login",
            "done",
            "login-failure-row-lock-release",
        )


def _change_steps(state: AuthRaceState, mutation: AuthMutation) -> Iterable[tuple[str, AuthRaceState]]:
    pc = state.pc_change
    if pc == "waiting":
        yield from _acquire(state, "change", mutation)
        return
    if pc == "locked":
        yield "password rotation verifies the current password inside the row lock", replace(
            state,
            pc_change="verified",
            events=state.events + (f"change-verify-current:gen{state.password_gen}",),
        )
        return
    if pc == "verified":
        if mutation == "skip-pre-revoke":
            yield "mutation: rotation skips the pre-commit revoke-other-sessions barrier", replace(
                state,
                pc_change="pre-revoked",
                events=state.events + ("mutation-skip-pre-revoke",),
            )
            return
        yield "password rotation revokes other indexed sessions before replacing the hash", replace(
            state,
            pc_change="pre-revoked",
            events=state.events + ("pre-commit-revoke-other-sessions",),
        )
        return
    if pc == "pre-revoked":
        clock = state.clock + 1
        yield "password rotation commits the new hash and releases the user row lock", replace(
            state,
            pc_change="rotated",
            clock=clock,
            password_gen=1,
            rotation_time=clock,
            lock_holders=tuple(holder for holder in state.lock_holders if holder != "change"),
            events=state.events + ("password-rotate-commit", "change-row-lock-release"),
        )
        return
    if pc == "rotated":
        yield "password rotation repeats revoke-other-sessions after commit before success", replace(
            state,
            pc_change="done",
            change_result="success",
            events=state.events + ("post-commit-revoke-other-sessions", "change-return-success"),
        )


def auth_steps(state: AuthRaceState, mutation: AuthMutation) -> Iterable[tuple[str, AuthRaceState]]:
    if state.terminal:
        return
    for actor, steps in (("login", _login_steps), ("change", _change_steps)):
        if _pc(state, actor) != "done":
            yield from steps(state, mutation)
    if state.pc_login == "done" and state.pc_change == "done":
        yield "both credential actors have settled", replace(state, terminal=True)


def credential_row_critical_sections_never_overlap(state: AuthRaceState) -> bool:
    return len(state.lock_holders) <= 1


def password_verification_never_runs_outside_the_row_lock(state: AuthRaceState) -> bool:
    return not state.verify_outside_lock


def no_post_rotation_token_was_verified_against_a_prerotation_hash(state: AuthRaceState) -> bool:  # noqa: N801 - invariant spelling is intentional
    if state.rotation_time is None:
        return True
    return all(not (issued_at > state.rotation_time and token_gen < state.password_gen) for _, token_gen, issued_at in state.tokens)


def password_rotation_preserves_verify_prerevoke_commit_postrevoke_success_order(state: AuthRaceState) -> bool:
    if not state.terminal or state.change_result != "success":
        return True
    required = (
        "change-verify-current:gen0",
        "pre-commit-revoke-other-sessions",
        "password-rotate-commit",
        "post-commit-revoke-other-sessions",
        "change-return-success",
    )
    positions = []
    for event in required:
        if event not in state.events:
            return False
        positions.append(state.events.index(event))
    return positions == sorted(positions)


def rejected_password_logins_never_issue_tokens(state: AuthRaceState) -> bool:
    if not state.terminal or state.scenario != "wrong-login-race":
        return True
    return state.login_result == "failed" and not any(name == "wrong-password" for name, _, _ in state.tokens)


def fmt_auth_race(state: AuthRaceState) -> str:
    return f"auth-race[{state.scenario}, holders={state.lock_holders}, gen={state.password_gen}, tokens={len(state.tokens)}]"


# ── Machine 2: session index, malformed timestamps, revoke-before, TTL ────

SessionMutation = Literal[
    "none",
    "skip-index-failure",
    "accept-nonfinite",
    "static-cutoff",
    "keep-all-sids",
    "unbounded-ttl",
]

SESSION_CASES = (
    "normal-revocation",
    "write-failure",
    "nonfinite-iat",
    "repeated-cutoff",
    "ttl-ceiling",
)

SESSION_TTL_CEILING = 200


@dataclass(frozen=True)
class SessionBoundaryState:
    case: str
    phase: int = 0
    terminal: bool = False
    index: tuple[tuple[str, float | None, float], ...] = ()
    cutoff: float | None = None
    keep_sid: str = ""
    revoked_before_ttl: int | None = None
    token_issued: bool = False
    validations: tuple[tuple[str, bool], ...] = ()
    events: tuple[str, ...] = ()


SESSION_INITIAL = tuple(SessionBoundaryState(case) for case in SESSION_CASES)


def _base_index(case: str) -> tuple[tuple[str, float | None, float], ...]:
    if case == "ttl-ceiling":
        return (("sold", 10.0, 180.0), ("skeep", 20.0, 180.0))
    if case == "nonfinite-iat":
        return (("sbad", None, 100.0), ("skeep", 20.0, 120.0))
    return (("sold", 10.0, 100.0), ("skeep", 20.0, 120.0))


def _validate_session(entry: tuple[str, float | None, float], cutoff: float | None, keep_sid: str, mutation: SessionMutation) -> bool:
    sid, iat, _exp = entry
    if iat is None:
        return mutation == "accept-nonfinite"
    if cutoff is None:
        return True
    if mutation == "keep-all-sids":
        return True
    if sid == keep_sid:
        return True
    return iat > cutoff


def session_steps(state: SessionBoundaryState, mutation: SessionMutation) -> Iterable[tuple[str, SessionBoundaryState]]:
    if state.terminal:
        return

    if state.phase == 0:
        if state.case == "write-failure":
            if mutation == "skip-index-failure":
                yield "mutation: session-index write failure is ignored and the token is issued", replace(
                    state,
                    phase=4,
                    token_issued=True,
                    events=state.events + ("mutation-index-write-loss", "token-issue"),
                )
            else:
                yield "session-index write failure closes the token issuance path with 503", replace(
                    state,
                    phase=4,
                    token_issued=False,
                    events=state.events + ("session-index-write-failed", "return-503-no-token"),
                )
            return
        yield "register finite session metadata in the shared index", replace(
            state,
            phase=1,
            index=_base_index(state.case),
            events=state.events + ("session-index-write",),
        )
        return

    if state.phase == 1:
        yield "write the first revoke-before cutoff pinned to the surviving session id", replace(
            state,
            phase=2,
            cutoff=30.0,
            keep_sid="skeep",
            events=state.events + ("revoke-before-write:30",),
        )
        return

    if state.phase == 2:
        if state.case == "repeated-cutoff":
            second = 30.0 if mutation == "static-cutoff" else 30.000001
            yield "write a repeated concurrent revoke-before cutoff", replace(
                state,
                phase=3,
                cutoff=second,
                events=state.events + (f"revoke-before-write:{second}",),
            )
            return
        yield "revoke-before remains a single authoritative record without a concurrent writer", replace(
            state,
            phase=3,
            events=state.events + ("revoke-before-stable",),
        )
        return

    if state.phase == 3:
        validations = tuple((entry[0], _validate_session(entry, state.cutoff, state.keep_sid, mutation)) for entry in state.index)
        yield "validate indexed sessions against revoke-before using finite issued-at timestamps", replace(
            state,
            phase=4,
            validations=validations,
            events=state.events + tuple(f"validate:{sid}:{'accept' if ok else 'reject'}" for sid, ok in validations),
        )
        return

    if state.phase == 4:
        if state.case == "write-failure":
            yield "settle the failed index-write case", replace(state, terminal=True)
            return
        farthest_exp = max(exp for _sid, _iat, exp in state.index)
        cutoff = state.cutoff or 0.0
        ttl = 999_999 if mutation == "unbounded-ttl" else min(SESSION_TTL_CEILING, max(1, int(farthest_exp - cutoff)))
        yield "retain revoke-before only for a finite bounded TTL derived from live session expiry", replace(
            state,
            terminal=True,
            revoked_before_ttl=ttl,
            events=state.events + (f"revoke-before-ttl:{ttl}",),
        )


def session_index_write_failure_never_issues_a_token(state: SessionBoundaryState) -> bool:
    if not state.terminal or state.case != "write-failure":
        return True
    return not state.token_issued and "return-503-no-token" in state.events


def malformed_or_nonfinite_session_timestamps_fail_closed(state: SessionBoundaryState) -> bool:
    if not state.terminal or state.case != "nonfinite-iat":
        return True
    return ("sbad", False) in state.validations


def repeated_revoke_before_cutoffs_strictly_increase(state: SessionBoundaryState) -> bool:
    if not state.terminal or state.case != "repeated-cutoff":
        return True
    writes = [float(event.split(":", 1)[1]) for event in state.events if event.startswith("revoke-before-write:")]
    return len(writes) == 2 and writes[1] > writes[0]


def revoke_before_rejects_old_sessions_but_preserves_only_the_exact_keep_sid(state: SessionBoundaryState) -> bool:
    if not state.terminal or state.case not in {"normal-revocation", "repeated-cutoff", "ttl-ceiling"}:
        return True
    return ("sold", False) in state.validations and ("skeep", True) in state.validations


def revoke_before_retention_ttl_is_positive_finite_and_bounded(state: SessionBoundaryState) -> bool:
    if not state.terminal or state.case == "write-failure":
        return True
    ttl = state.revoked_before_ttl
    return ttl is not None and 1 <= ttl <= SESSION_TTL_CEILING


def fmt_session_boundary(state: SessionBoundaryState) -> str:
    return f"session[{state.case}, cutoff={state.cutoff}, validations={state.validations}, ttl={state.revoked_before_ttl}]"


def _check(model: str, invariant: str, initial, steps, predicate, mutation="none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: steps(state, mutation),
        holds=predicate,
    )


AUTH_SPECS = (
    ("credential row critical sections never overlap", credential_row_critical_sections_never_overlap),
    ("password verification never runs outside the row lock", password_verification_never_runs_outside_the_row_lock),
    ("no post rotation token was verified against a prerotation hash", no_post_rotation_token_was_verified_against_a_prerotation_hash),
    ("password rotation preserves verify prerevoke commit postrevoke success order", password_rotation_preserves_verify_prerevoke_commit_postrevoke_success_order),
    ("rejected password logins never issue tokens", rejected_password_logins_never_issue_tokens),
)

SESSION_SPECS = (
    ("session index write failure never issues a token", session_index_write_failure_never_issues_a_token),
    ("malformed or nonfinite session timestamps fail closed", malformed_or_nonfinite_session_timestamps_fail_closed),
    ("repeated revoke before cutoffs strictly increase", repeated_revoke_before_cutoffs_strictly_increase),
    ("revoke before rejects old sessions but preserves only the exact keep sid", revoke_before_rejects_old_sessions_but_preserves_only_the_exact_keep_sid),
    ("revoke before retention ttl is positive finite and bounded", revoke_before_retention_ttl_is_positive_finite_and_bounded),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(AUTH_MODEL, name, AUTH_INITIAL, auth_steps, predicate), fmt_auth_race, "proved")
            for name, predicate in AUTH_SPECS
        ]
        checks.extend(
            (_check(SESSION_MODEL, name, SESSION_INITIAL, session_steps, predicate), fmt_session_boundary, "proved")
            for name, predicate in SESSION_SPECS
        )
        return checks

    checks = []
    auth_variants = (
        ("overlap-lock", "mutation overlapping credential row locks breaks serialization", credential_row_critical_sections_never_overlap),
        ("verify-outside-lock", "mutation verifying outside the row lock reopens the password race", password_verification_never_runs_outside_the_row_lock),
        ("overlap-lock", "mutation overlapping login and rotation can issue a stale post-rotation token", no_post_rotation_token_was_verified_against_a_prerotation_hash),
        ("skip-pre-revoke", "mutation skipping pre-commit revocation breaks the password rotation ordering barrier", password_rotation_preserves_verify_prerevoke_commit_postrevoke_success_order),
        ("issue-wrong-password", "mutation issuing after a rejected password destroys authentication soundness", rejected_password_logins_never_issue_tokens),
    )
    checks.extend(
        (_check(AUTH_MODEL, invariant, AUTH_INITIAL, auth_steps, predicate, mutation), fmt_auth_race, "counterexample")
        for mutation, invariant, predicate in auth_variants
    )
    session_variants = (
        ("skip-index-failure", "mutation ignoring session-index write failure issues an untracked token", session_index_write_failure_never_issues_a_token),
        ("accept-nonfinite", "mutation accepting nonfinite session timestamps bypasses fail-closed validation", malformed_or_nonfinite_session_timestamps_fail_closed),
        ("static-cutoff", "mutation reusing a revoke-before cutoff loses concurrent revocation monotonicity", repeated_revoke_before_cutoffs_strictly_increase),
        ("keep-all-sids", "mutation treating every sid as the keeper defeats revoke-before", revoke_before_rejects_old_sessions_but_preserves_only_the_exact_keep_sid),
        ("unbounded-ttl", "mutation removing the revoke-before TTL bound expands revocation storage without bound", revoke_before_retention_ttl_is_positive_finite_and_bounded),
    )
    checks.extend(
        (_check(SESSION_MODEL, invariant, SESSION_INITIAL, session_steps, predicate, mutation), fmt_session_boundary, "counterexample")
        for mutation, invariant, predicate in session_variants
    )
    return checks
