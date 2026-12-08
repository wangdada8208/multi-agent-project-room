"""Model 57 — Wave 112D grant issuance and verification boundaries.

Grounding in Wave 112D (PR #347) on origin/main:

- ``workers/xmtp-member/src/grant.ts`` validates grant expiry as a strict UTC
  ISO timestamp with a real calendar date, rather than relying on JavaScript's
  lenient ``Date.parse`` coercion.
- Verification fails closed when both payload and expected hash are absent,
  treats invalid verifier clocks as expired, checks owner/audience before
  expiry, checks payload binding before signature validity, and requires
  ``max_uses === 1`` plus a 64 lowercase hex payload hash.
- Issuance rejects invalid clocks and Date-range overflow instead of emitting
  a grant that can never expire or cannot be represented as ISO UTC.

The model is case exhaustive over the finite verification boundary classes;
cryptographic verification itself is represented as a boolean oracle because
the signature algorithm is outside the finite transition system.  Production
message construction and call order are pinned by source anchors.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

GRANT_VERIFY_MODEL = "wave112d-grant-strict-utc-expiry-payload-failclosed-verify-order"
GRANT_ISSUE_MODEL = "wave112d-grant-issue-valid-clock-safe-expiry-boundary"

# ── Machine 1: strict verification pipeline ───────────────────────────────

# Each dimension is a finite boundary class in the production verifier.
# payload_mode: ok, missing, mismatch.
VERIFY_CASES = {
    "valid": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                  owner=True, audience=True, expiry_future=True, clock_valid=True,
                  payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "expiry-not-date": dict(lenient_date=False, strict_date=False, real_calendar=False, utc_exact=False,
                            owner=True, audience=True, expiry_future=True, clock_valid=True,
                            payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "expiry-feb30": dict(lenient_date=True, strict_date=True, real_calendar=False, utc_exact=True,
                         owner=True, audience=True, expiry_future=True, clock_valid=True,
                         payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "expiry-offset-zone": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=False,
                               owner=True, audience=True, expiry_future=True, clock_valid=True,
                               payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "expiry-four-digit-ms": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=False,
                                 owner=True, audience=True, expiry_future=True, clock_valid=True,
                                 payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "expiry-equal-now": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                             owner=True, audience=True, expiry_future=False, clock_valid=True,
                             payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "missing-payload": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                            owner=True, audience=True, expiry_future=True, clock_valid=True,
                            payload="missing", hash_shape=True, maxuses_one=True, signature=True),
    "null-payload-mismatch": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                                  owner=True, audience=True, expiry_future=True, clock_valid=True,
                                  payload="mismatch", hash_shape=True, maxuses_one=True, signature=True),
    "missing-payload-bad-signature": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                                          owner=True, audience=True, expiry_future=True, clock_valid=True,
                                          payload="missing", hash_shape=True, maxuses_one=True, signature=False),
    "mismatch-bad-signature": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                                   owner=True, audience=True, expiry_future=True, clock_valid=True,
                                   payload="mismatch", hash_shape=True, maxuses_one=True, signature=False),
    "wrong-owner-expired": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                                owner=False, audience=True, expiry_future=False, clock_valid=True,
                                payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "wrong-audience-missing-payload": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                                           owner=True, audience=False, expiry_future=True, clock_valid=True,
                                           payload="missing", hash_shape=True, maxuses_one=True, signature=True),
    "bad-signature": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                          owner=True, audience=True, expiry_future=True, clock_valid=True,
                          payload="ok", hash_shape=True, maxuses_one=True, signature=False),
    "invalid-clock-nan": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                              owner=True, audience=True, expiry_future=True, clock_valid=False,
                              payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "invalid-clock-infinity": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                                   owner=True, audience=True, expiry_future=True, clock_valid=False,
                                   payload="ok", hash_shape=True, maxuses_one=True, signature=True),
    "bad-hash-shape": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                           owner=True, audience=True, expiry_future=True, clock_valid=True,
                           payload="ok", hash_shape=False, maxuses_one=True, signature=True),
    "maxuses-two": dict(lenient_date=True, strict_date=True, real_calendar=True, utc_exact=True,
                        owner=True, audience=True, expiry_future=True, clock_valid=True,
                        payload="ok", hash_shape=True, maxuses_one=False, signature=True),
}

GrantVerifyMutation = Literal[
    "none",
    "dateparse-only",
    "expiry-nan-open",
    "missing-payload-accepts",
    "signature-before-payload",
    "lax-maxuses",
    "lax-hash-shape",
]


@dataclass(frozen=True)
class GrantVerifyState:
    case: str
    terminal: bool = False
    ok: bool = False
    reason: str = ""
    events: tuple[str, ...] = ()


GRANT_VERIFY_INITIAL = tuple(GrantVerifyState(case) for case in VERIFY_CASES)


def _structural_grant_valid(dim: dict, mutation: GrantVerifyMutation) -> bool:
    if mutation == "dateparse-only":
        timestamp_ok = dim["lenient_date"]
    else:
        timestamp_ok = dim["strict_date"] and dim["real_calendar"] and dim["utc_exact"]
    hash_ok = dim["hash_shape"] or mutation == "lax-hash-shape"
    maxuses_ok = dim["maxuses_one"] or mutation == "lax-maxuses"
    return timestamp_ok and hash_ok and maxuses_ok


def grant_verify_steps(state: GrantVerifyState, mutation: GrantVerifyMutation) -> Iterable[tuple[str, GrantVerifyState]]:
    if state.terminal:
        return
    dim = VERIFY_CASES[state.case]
    events = state.events + ("validate-grant-structure",)
    if not _structural_grant_valid(dim, mutation):
        yield "reject malformed grant structure before any owner audience expiry payload or signature check", replace(
            state, terminal=True, reason="malformed", events=events + ("reject-malformed",)
        )
        return

    events += ("check-owner",)
    if not dim["owner"]:
        yield "reject wrong owner before expiry and payload checks", replace(
            state, terminal=True, reason="wrong_owner", events=events + ("reject-wrong-owner",)
        )
        return
    events += ("check-audience",)
    if not dim["audience"]:
        yield "reject wrong audience before expiry and payload checks", replace(
            state, terminal=True, reason="wrong_audience", events=events + ("reject-wrong-audience",)
        )
        return

    clock_valid = dim["clock_valid"] or mutation == "expiry-nan-open"
    events += ("check-clock-and-expiry",)
    if not clock_valid or not dim["expiry_future"]:
        yield "reject invalid verifier clocks and expired grants as expired", replace(
            state, terminal=True, reason="expired", events=events + ("reject-expired",)
        )
        return

    payload_ok = dim["payload"] == "ok" or (dim["payload"] == "missing" and mutation == "missing-payload-accepts")
    signature_ok = dim["signature"]
    if mutation == "signature-before-payload":
        events += ("check-signature-before-payload",)
        if not signature_ok:
            yield "mutation: reject bad signature before payload binding", replace(
                state, terminal=True, reason="bad_signature", events=events + ("reject-bad-signature",)
            )
            return
        events += ("check-payload-binding",)
        if not payload_ok:
            yield "reject missing or mismatched payload binding after signature in the mutated order", replace(
                state, terminal=True, reason="payload_mismatch", events=events + ("reject-payload-mismatch",)
            )
            return
    else:
        events += ("check-payload-binding",)
        if not payload_ok:
            yield "fail closed as payload_mismatch when payload or expected hash is absent or different", replace(
                state, terminal=True, reason="payload_mismatch", events=events + ("reject-payload-mismatch",)
            )
            return
        events += ("check-signature",)
        if not signature_ok:
            yield "reject a bad owner signature only after the payload binding passes", replace(
                state, terminal=True, reason="bad_signature", events=events + ("reject-bad-signature",)
            )
            return

    yield "accept only a structurally strict unexpired exactly bound correctly signed grant", replace(
        state, terminal=True, ok=True, events=events + ("accept-valid-grant",)
    )


def grant_malformed_timestamps_never_verify_even_with_valid_signature(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case not in {"expiry-not-date", "expiry-feb30", "expiry-offset-zone", "expiry-four-digit-ms"}:
        return True
    return not state.ok and state.reason == "malformed"


def grant_expiry_requires_a_real_calendar_date(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case != "expiry-feb30":
        return True
    return state.reason == "malformed" and not state.ok


def grant_expiry_requires_exact_utc_iso_shape(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case not in {"expiry-offset-zone", "expiry-four-digit-ms"}:
        return True
    return state.reason == "malformed" and not state.ok


def grant_expiration_is_strict_and_invalid_clocks_fail_closed(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case not in {"expiry-equal-now", "invalid-clock-nan", "invalid-clock-infinity"}:
        return True
    return state.reason == "expired" and not state.ok


def missing_grant_payload_or_hash_fails_closed_as_payload_mismatch(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case not in {"missing-payload", "missing-payload-bad-signature"}:
        return True
    return state.reason == "payload_mismatch" and not state.ok


def grant_owner_and_audience_checks_precede_expiry_payload_and_signature(state: GrantVerifyState) -> bool:
    if not state.terminal:
        return True
    if state.case == "wrong-owner-expired":
        return state.reason == "wrong_owner"
    if state.case == "wrong-audience-missing-payload":
        return state.reason == "wrong_audience"
    if state.reason not in {"malformed", "wrong_owner", "wrong_audience"}:
        return "check-owner" in state.events and "check-audience" in state.events
    return True


def grant_payload_binding_precedes_signature_validation(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case not in {"missing-payload-bad-signature", "mismatch-bad-signature"}:
        return True
    return state.reason == "payload_mismatch"


def grant_success_requires_every_boundary_dimension(state: GrantVerifyState) -> bool:
    if not state.terminal:
        return True
    if state.case == "valid":
        return state.ok
    return not state.ok


def grant_payload_hash_and_single_use_shape_are_strict(state: GrantVerifyState) -> bool:
    if not state.terminal or state.case not in {"bad-hash-shape", "maxuses-two"}:
        return True
    return state.reason == "malformed" and not state.ok


def grant_verification_checks_run_in_failclosed_security_order(state: GrantVerifyState) -> bool:
    if not state.terminal or not state.ok:
        return True
    order = [
        "validate-grant-structure",
        "check-owner",
        "check-audience",
        "check-clock-and-expiry",
        "check-payload-binding",
        "check-signature",
    ]
    positions = [state.events.index(event) for event in order if event in state.events]
    return len(positions) == len(order) and positions == sorted(positions)


def fmt_grant_verify(state: GrantVerifyState) -> str:
    return f"grantverify[{state.case}, ok={state.ok}, reason={state.reason or '-'}]"


# ── Machine 2: issuance clock and expiry overflow boundary ────────────────

MAX_DATE_UNIX_MS = 8_640_000_000_000_000
GRANT_TTL_MS = 10 * 60 * 1000

# case -> now ms; None means non-finite clock
GRANT_ISSUE_CASES = {
    "valid-normal": 1_000_000,
    "invalid-nan": None,
    "invalid-infinity": None,
    "positive-overflow": MAX_DATE_UNIX_MS - 1,
    "negative-overflow": -MAX_DATE_UNIX_MS - GRANT_TTL_MS - 1,
    "positive-edge-valid": MAX_DATE_UNIX_MS - GRANT_TTL_MS,
    "negative-edge-valid": -MAX_DATE_UNIX_MS + GRANT_TTL_MS,
}

GrantIssueMutation = Literal[
    "none",
    "accept-invalid-clock",
    "unclamped-overflow",
    "non-iso-expiry",
    "multiuse-grant",
]


@dataclass(frozen=True)
class GrantIssueState:
    case: str
    terminal: bool = False
    outcome: str = ""
    expiry_ms: int | None = None
    iso_utc: bool = False
    maxuses_one: bool = True
    payload_hash_hex64: bool = True
    events: tuple[str, ...] = ()


GRANT_ISSUE_INITIAL = tuple(GrantIssueState(case) for case in GRANT_ISSUE_CASES)


def grant_issue_steps(state: GrantIssueState, mutation: GrantIssueMutation) -> Iterable[tuple[str, GrantIssueState]]:
    if state.terminal:
        return
    now = GRANT_ISSUE_CASES[state.case]
    events = state.events + ("read-issuer-clock",)
    if now is None and mutation != "accept-invalid-clock":
        yield "reject a non finite issuer clock before grant construction", replace(
            state, terminal=True, outcome="error-invalid-clock", events=events + ("reject-invalid-grant-clock",)
        )
        return
    if now is None:
        yield "mutation: issue a grant from a non finite clock", replace(
            state,
            terminal=True,
            outcome="issued",
            expiry_ms=None,
            iso_utc=False,
            maxuses_one=mutation != "multiuse-grant",
            events=events + ("mutation-accept-invalid-clock",),
        )
        return

    expiry = now + GRANT_TTL_MS
    overflow = abs(expiry) > MAX_DATE_UNIX_MS
    if overflow and mutation == "unclamped-overflow":
        yield "mutation: emit an unrepresentable overflow expiry", replace(
            state,
            terminal=True,
            outcome="issued",
            expiry_ms=expiry,
            iso_utc=False,
            maxuses_one=mutation != "multiuse-grant",
            events=events + ("mutation-unclamped-overflow",),
        )
        return
    if overflow:
        yield "reject grant expiry overflow instead of emitting an unrepresentable timestamp", replace(
            state, terminal=True, outcome="error-expiry-overflow", events=events + ("reject-grant-expiry-overflow",)
        )
        return

    yield "issue a single use grant with canonical payload hash and strict ISO UTC expiry", replace(
        state,
        terminal=True,
        outcome="issued",
        expiry_ms=expiry,
        iso_utc=mutation != "non-iso-expiry",
        maxuses_one=mutation != "multiuse-grant",
        payload_hash_hex64=True,
        events=events + ("canonical-payload-hash", "serialize-expiry-iso-utc", "set-maxuses-one"),
    )


def grant_issue_rejects_nonfinite_clocks(state: GrantIssueState) -> bool:
    if not state.terminal or state.case not in {"invalid-nan", "invalid-infinity"}:
        return True
    return state.outcome == "error-invalid-clock" and state.expiry_ms is None


def grant_issue_rejects_date_range_overflow(state: GrantIssueState) -> bool:
    if not state.terminal or state.case not in {"positive-overflow", "negative-overflow"}:
        return True
    return state.outcome == "error-expiry-overflow" and state.expiry_ms is None


def issued_grant_expiry_is_exactly_ttl_after_a_valid_clock(state: GrantIssueState) -> bool:
    if not state.terminal or state.outcome != "issued" or state.expiry_ms is None:
        return True
    now = GRANT_ISSUE_CASES[state.case]
    return now is not None and state.expiry_ms == now + GRANT_TTL_MS and abs(state.expiry_ms) <= MAX_DATE_UNIX_MS


def issued_grant_expiry_is_strict_iso_utc(state: GrantIssueState) -> bool:
    return not state.terminal or state.outcome != "issued" or state.iso_utc


def issued_grants_are_single_use_with_canonical_hex_payload_hashes(state: GrantIssueState) -> bool:
    return not state.terminal or state.outcome != "issued" or (state.maxuses_one and state.payload_hash_hex64)


def fmt_grant_issue(state: GrantIssueState) -> str:
    return f"grantissue[{state.case}, outcome={state.outcome or '-'}, expiry={state.expiry_ms}]"


# ── Check wiring ───────────────────────────────────────────────────────────


def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


GRANT_VERIFY_SPECS = (
    ("grant malformed timestamps never verify even with valid signature", grant_malformed_timestamps_never_verify_even_with_valid_signature),
    ("grant expiry requires a real calendar date", grant_expiry_requires_a_real_calendar_date),
    ("grant expiry requires exact UTC ISO shape", grant_expiry_requires_exact_utc_iso_shape),
    ("grant expiration is strict and invalid clocks fail closed", grant_expiration_is_strict_and_invalid_clocks_fail_closed),
    ("missing grant payload or hash fails closed as payload mismatch", missing_grant_payload_or_hash_fails_closed_as_payload_mismatch),
    ("grant owner and audience checks precede expiry payload and signature", grant_owner_and_audience_checks_precede_expiry_payload_and_signature),
    ("grant payload binding precedes signature validation", grant_payload_binding_precedes_signature_validation),
    ("grant success requires every boundary dimension", grant_success_requires_every_boundary_dimension),
    ("grant payload hash and single use shape are strict", grant_payload_hash_and_single_use_shape_are_strict),
    ("grant verification checks run in failclosed security order", grant_verification_checks_run_in_failclosed_security_order),
)

GRANT_ISSUE_SPECS = (
    ("grant issue rejects nonfinite clocks", grant_issue_rejects_nonfinite_clocks),
    ("grant issue rejects Date range overflow", grant_issue_rejects_date_range_overflow),
    ("issued grant expiry is exactly TTL after a valid clock", issued_grant_expiry_is_exactly_ttl_after_a_valid_clock),
    ("issued grant expiry is strict ISO UTC", issued_grant_expiry_is_strict_iso_utc),
    ("issued grants are single use with canonical hex payload hashes", issued_grants_are_single_use_with_canonical_hex_payload_hashes),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(GRANT_VERIFY_MODEL, name, GRANT_VERIFY_INITIAL, grant_verify_steps, predicate), fmt_grant_verify, "proved")
            for name, predicate in GRANT_VERIFY_SPECS
        ]
        checks.extend(
            (_check(GRANT_ISSUE_MODEL, name, GRANT_ISSUE_INITIAL, grant_issue_steps, predicate), fmt_grant_issue, "proved")
            for name, predicate in GRANT_ISSUE_SPECS
        )
        return checks

    checks = []
    verify_variants = (
        ("dateparse-only", "mutation using lenient Dateparse admits malformed grant expiry timestamps", grant_malformed_timestamps_never_verify_even_with_valid_signature),
        ("expiry-nan-open", "mutation treating invalid verifier clocks as valid can make expiry comparison meaningless", grant_expiration_is_strict_and_invalid_clocks_fail_closed),
        ("missing-payload-accepts", "mutation accepting absent payload or hash breaks the execution parameter binding", missing_grant_payload_or_hash_fails_closed_as_payload_mismatch),
        ("signature-before-payload", "mutation checking signature before payload changes failclosed reason precedence", grant_payload_binding_precedes_signature_validation),
        ("lax-maxuses", "mutation allowing multiuse grants breaks single use authorization", grant_payload_hash_and_single_use_shape_are_strict),
        ("lax-hash-shape", "mutation allowing malformed payload hashes breaks canonical binding shape", grant_payload_hash_and_single_use_shape_are_strict),
    )
    checks.extend(
        (_check(GRANT_VERIFY_MODEL, invariant, GRANT_VERIFY_INITIAL, grant_verify_steps, predicate, mutation), fmt_grant_verify, "counterexample")
        for mutation, invariant, predicate in verify_variants
    )
    issue_variants = (
        ("accept-invalid-clock", "mutation accepting invalid issuer clocks emits unusable expiry", grant_issue_rejects_nonfinite_clocks),
        ("unclamped-overflow", "mutation ignoring expiry overflow emits timestamps outside the Date range", grant_issue_rejects_date_range_overflow),
        ("non-iso-expiry", "mutation serializing expiry outside ISO UTC breaks verifier interoperability", issued_grant_expiry_is_strict_iso_utc),
        ("multiuse-grant", "mutation issuing multiuse grants violates single use authorization", issued_grants_are_single_use_with_canonical_hex_payload_hashes),
    )
    checks.extend(
        (_check(GRANT_ISSUE_MODEL, invariant, GRANT_ISSUE_INITIAL, grant_issue_steps, predicate, mutation), fmt_grant_issue, "counterexample")
        for mutation, invariant, predicate in issue_variants
    )
    return checks
