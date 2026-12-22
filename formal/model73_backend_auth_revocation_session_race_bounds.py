"""Model 73 — backend authentication revocation and session race boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'backend-auth-revocation-session-race-boundary'

CASE_ORDER = ('username-allocation-bounded-collision-retry', 'agent-enrollment-hmac-before-write', 'register-email-existing-rejected-before-otp-issue', 'email-send-failure-revokes-otp', 'login-otp-issued-only-active-human', 'unknown-login-email-reserves-cooldown', 'email-register-otp-consumed-before-account-lookup', 'email-register-race-rollback-conflict', 'email-login-otp-consumed-before-user-lookup', 'password-email-login-matches-only-human', 'ambiguous-username-no-login', 'timing-dummy-hash-blocks-enumeration', 'inactive-password-checked-after-verify', 'google-unverified-local-email-no-autobind', 'google-existing-binding-check-before-insert', 'google-binding-race-rollback-conflict', 'password-change-requires-human-session', 'password-postcommit-revocation-failure-honest-503', 'revoke-other-requires-human-session-sid', 'ws-ticket-store-unavailable-failclosed')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'username-allocation-bounded-collision-retry': ('generated usernames use bounded random collision retries before a larger random fallback', ('guard:username-allocation-bounded-collision-retry', 'boundary:closed'), ('guard-broken:username-allocation-bounded-collision-retry', 'risk:username-allocation-bounded-collision-retry-boundary-broken')),
    'agent-enrollment-hmac-before-write': ('agent registration requires constant-time administrator authorization before account insertion', ('guard:agent-enrollment-hmac-before-write', 'boundary:closed'), ('guard-broken:agent-enrollment-hmac-before-write', 'risk:agent-enrollment-hmac-before-write-boundary-broken')),
    'register-email-existing-rejected-before-otp-issue': ('registration codes are not issued for an already registered email address', ('guard:register-email-existing-rejected-before-otp-issue', 'boundary:closed'), ('guard-broken:register-email-existing-rejected-before-otp-issue', 'risk:register-email-existing-rejected-before-otp-issue-boundary-broken')),
    'email-send-failure-revokes-otp': ('a failed registration email delivery revokes the unused OTP before rethrowing', ('guard:email-send-failure-revokes-otp', 'boundary:closed'), ('guard-broken:email-send-failure-revokes-otp', 'risk:email-send-failure-revokes-otp-boundary-broken')),
    'login-otp-issued-only-active-human': ('login OTPs are issued only for an existing active human account', ('guard:login-otp-issued-only-active-human', 'boundary:closed'), ('guard-broken:login-otp-issued-only-active-human', 'risk:login-otp-issued-only-active-human-boundary-broken')),
    'unknown-login-email-reserves-cooldown': ('unknown or non-human login emails still reserve OTP cooldown to resist enumeration', ('guard:unknown-login-email-reserves-cooldown', 'boundary:closed'), ('guard-broken:unknown-login-email-reserves-cooldown', 'risk:unknown-login-email-reserves-cooldown-boundary-broken')),
    'email-register-otp-consumed-before-account-lookup': ('email registration consumes the OTP before checking account existence', ('guard:email-register-otp-consumed-before-account-lookup', 'boundary:closed'), ('guard-broken:email-register-otp-consumed-before-account-lookup', 'risk:email-register-otp-consumed-before-account-lookup-boundary-broken')),
    'email-register-race-rollback-conflict': ('email registration uniqueness races roll back and become a 409 conflict', ('guard:email-register-race-rollback-conflict', 'boundary:closed'), ('guard-broken:email-register-race-rollback-conflict', 'risk:email-register-race-rollback-conflict-boundary-broken')),
    'email-login-otp-consumed-before-user-lookup': ('email login consumes the OTP before looking up whether the account exists', ('guard:email-login-otp-consumed-before-user-lookup', 'boundary:closed'), ('guard-broken:email-login-otp-consumed-before-user-lookup', 'risk:email-login-otp-consumed-before-user-lookup-boundary-broken')),
    'password-email-login-matches-only-human': ('password login through an email address can match only a human account', ('guard:password-email-login-matches-only-human', 'boundary:closed'), ('guard-broken:password-email-login-matches-only-human', 'risk:password-email-login-matches-only-human-boundary-broken')),
    'ambiguous-username-no-login': ('ambiguous username matches cannot authenticate as any account', ('guard:ambiguous-username-no-login', 'boundary:closed'), ('guard-broken:ambiguous-username-no-login', 'risk:ambiguous-username-no-login-boundary-broken')),
    'timing-dummy-hash-blocks-enumeration': ('unknown and passwordless accounts still verify against a constant dummy hash', ('guard:timing-dummy-hash-blocks-enumeration', 'boundary:closed'), ('guard-broken:timing-dummy-hash-blocks-enumeration', 'risk:timing-dummy-hash-blocks-enumeration-boundary-broken')),
    'inactive-password-checked-after-verify': ('inactive password accounts are rejected only after the password verification path completes', ('guard:inactive-password-checked-after-verify', 'boundary:closed'), ('guard-broken:inactive-password-checked-after-verify', 'risk:inactive-password-checked-after-verify-boundary-broken')),
    'google-unverified-local-email-no-autobind': ('Google login refuses automatic binding to an unverified local email account', ('guard:google-unverified-local-email-no-autobind', 'boundary:closed'), ('guard-broken:google-unverified-local-email-no-autobind', 'risk:google-unverified-local-email-no-autobind-boundary-broken')),
    'google-existing-binding-check-before-insert': ('an existing-account Google binding conflict is checked before the new binding row is inserted', ('guard:google-existing-binding-check-before-insert', 'boundary:closed'), ('guard-broken:google-existing-binding-check-before-insert', 'risk:google-existing-binding-check-before-insert-boundary-broken')),
    'google-binding-race-rollback-conflict': ('Google binding insert races roll back and surface as a conflict', ('guard:google-binding-race-rollback-conflict', 'boundary:closed'), ('guard-broken:google-binding-race-rollback-conflict', 'risk:google-binding-race-rollback-conflict-boundary-broken')),
    'password-change-requires-human-session': ('password rotation accepts only a human session carrying a session id', ('guard:password-change-requires-human-session', 'boundary:closed'), ('guard-broken:password-change-requires-human-session', 'risk:password-change-requires-human-session-boundary-broken')),
    'password-postcommit-revocation-failure-honest-503': ('failure of the post-commit revocation sweep is reported as unavailable rather than silent success', ('guard:password-postcommit-revocation-failure-honest-503', 'boundary:closed'), ('guard-broken:password-postcommit-revocation-failure-honest-503', 'risk:password-postcommit-revocation-failure-honest-503-boundary-broken')),
    'revoke-other-requires-human-session-sid': ('bulk revocation accepts only a human session carrying a session id', ('guard:revoke-other-requires-human-session-sid', 'boundary:closed'), ('guard-broken:revoke-other-requires-human-session-sid', 'risk:revoke-other-requires-human-session-sid-boundary-broken')),
    'ws-ticket-store-unavailable-failclosed': ('WebSocket ticket issuance fails closed when the ticket store is unavailable', ('guard:ws-ticket-store-unavailable-failclosed', 'boundary:closed'), ('guard-broken:ws-ticket-store-unavailable-failclosed', 'risk:ws-ticket-store-unavailable-failclosed-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model73[{s.case}, facts={s.facts}, outcome={s.outcome}]"


SPECS = declarative_specs(CASES, CASE_ORDER)


def run_checks(*, mutate: bool = False):
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=declarative_variants(CASES, CASE_ORDER),
        mutate=mutate,
        action="commit the modeled Wave 130A production boundary",
    )
