"""Model 76 — Wave 124B backend invite and authentication race boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave133a-backend-invite-auth-race-boundary"

CASE_ORDER = (
    "scope-list-cap-before-normalization",
    "scope-normalize-lower-dedupe-order",
    "forbidden-scope-exact-and-prefix-closed",
    "approved-scopes-normalized-before-subset",
    "optional-human-requires-active-human-token",
    "existing-permission-only-fills-empty-address",
    "invite-state-revoked-expired-capacity-order",
    "legacy-single-use-used-at-exhausted",
    "redemption-lookup-exact-token-key-latest",
    "invite-room-redemption-outer-join-preserves-missing-room",
    "pending-expiry-requires-pending-and-deadline",
    "capacity-failure-closed-before-revoked-expired",
    "legacy-touch-only-first-unconsumed-invite",
    "registration-success-keeps-rate-limit-reservation",
    "password-login-email-identifier-nfkc-lowercase-before-limiter",
    "password-login-success-preserves-ip-failure-trail",
    "google-login-user-flush-before-binding-one-commit",
    "password-change-postcommit-revoke-before-rate-release",
    "ws-ticket-response-closed-type-bounded-ttl",
    "allocate-username-normalizes-seed-and-bounds-base",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    "scope-list-cap-before-normalization": ("invite scope lists are size-capped before any scope normalization", ("guard:scope-list-cap-before-normalization", "boundary:closed"), ("guard-broken:scope-list-cap-before-normalization", "risk:scope-list-cap-before-normalization-boundary-broken")),
    "scope-normalize-lower-dedupe-order": ("invite scopes are trimmed lowercased validated and deduplicated in first-use order", ("guard:scope-normalize-lower-dedupe-order", "boundary:closed"), ("guard-broken:scope-normalize-lower-dedupe-order", "risk:scope-normalize-lower-dedupe-order-boundary-broken")),
    "forbidden-scope-exact-and-prefix-closed": ("forbidden invite scopes are a closed exact name and closed high-risk prefix set", ("guard:forbidden-scope-exact-and-prefix-closed", "boundary:closed"), ("guard-broken:forbidden-scope-exact-and-prefix-closed", "risk:forbidden-scope-exact-and-prefix-closed-boundary-broken")),
    "approved-scopes-normalized-before-subset": ("approved scopes are normalized and forbidden-checked before the proposed-scope subset test", ("guard:approved-scopes-normalized-before-subset", "boundary:closed"), ("guard-broken:approved-scopes-normalized-before-subset", "risk:approved-scopes-normalized-before-subset-boundary-broken")),
    "optional-human-requires-active-human-token": ("optional invite bearer authentication yields a user only for an active human token and account", ("guard:optional-human-requires-active-human-token", "boundary:closed"), ("guard-broken:optional-human-requires-active-human-token", "risk:optional-human-requires-active-human-token-boundary-broken")),
    "existing-permission-only-fills-empty-address": ("an existing permission absorbs a verified XMTP address only when its address field is empty", ("guard:existing-permission-only-fills-empty-address", "boundary:closed"), ("guard-broken:existing-permission-only-fills-empty-address", "risk:existing-permission-only-fills-empty-address-boundary-broken")),
    "invite-state-revoked-expired-capacity-order": ("invite state classifies revocation before expiry and expiry before capacity exhaustion", ("guard:invite-state-revoked-expired-capacity-order", "boundary:closed"), ("guard-broken:invite-state-revoked-expired-capacity-order", "risk:invite-state-revoked-expired-capacity-order-boundary-broken")),
    "legacy-single-use-used-at-exhausted": ("a legacy single-use invite with used_at is exhausted even when the numeric counter is stale", ("guard:legacy-single-use-used-at-exhausted", "boundary:closed"), ("guard-broken:legacy-single-use-used-at-exhausted", "risk:legacy-single-use-used-at-exhausted-boundary-broken")),
    "redemption-lookup-exact-token-key-latest": ("redemption lookup is keyed by exact token plus exactly one address or user key and reads the newest row", ("guard:redemption-lookup-exact-token-key-latest", "boundary:closed"), ("guard-broken:redemption-lookup-exact-token-key-latest", "risk:redemption-lookup-exact-token-key-latest-boundary-broken")),
    "invite-room-redemption-outer-join-preserves-missing-room": ("the invite redemption boundary query outer-joins room and redemption so a missing room stays distinct", ("guard:invite-room-redemption-outer-join-preserves-missing-room", "boundary:closed"), ("guard-broken:invite-room-redemption-outer-join-preserves-missing-room", "risk:invite-room-redemption-outer-join-preserves-missing-room-boundary-broken")),
    "pending-expiry-requires-pending-and-deadline": ("pending redemption expiry requires a pending row with a concrete deadline in the past", ("guard:pending-expiry-requires-pending-and-deadline", "boundary:closed"), ("guard-broken:pending-expiry-requires-pending-and-deadline", "risk:pending-expiry-requires-pending-and-deadline-boundary-broken")),
    "capacity-failure-closed-before-revoked-expired": ("invite capacity failure rechecks closed room then revoked then expired before reporting exhaustion", ("guard:capacity-failure-closed-before-revoked-expired", "boundary:closed"), ("guard-broken:capacity-failure-closed-before-revoked-expired", "risk:capacity-failure-closed-before-revoked-expired-boundary-broken")),
    "legacy-touch-only-first-unconsumed-invite": ("the legacy redeem marker is written only while used_at is still empty", ("guard:legacy-touch-only-first-unconsumed-invite", "boundary:closed"), ("guard-broken:legacy-touch-only-first-unconsumed-invite", "risk:legacy-touch-only-first-unconsumed-invite-boundary-broken")),
    "registration-success-keeps-rate-limit-reservation": ("successful account registration does not erase the registration rate-limit reservation", ("guard:registration-success-keeps-rate-limit-reservation", "boundary:closed"), ("guard-broken:registration-success-keeps-rate-limit-reservation", "risk:registration-success-keeps-rate-limit-reservation-boundary-broken")),
    "password-login-email-identifier-nfkc-lowercase-before-limiter": ("email password login rate limiting uses the NFKC lowercase email identity before account lookup", ("guard:password-login-email-identifier-nfkc-lowercase-before-limiter", "boundary:closed"), ("guard-broken:password-login-email-identifier-nfkc-lowercase-before-limiter", "risk:password-login-email-identifier-nfkc-lowercase-before-limiter-boundary-broken")),
    "password-login-success-preserves-ip-failure-trail": ("successful password login clears only the account-scoped failure record and preserves the IP attack trail", ("guard:password-login-success-preserves-ip-failure-trail", "boundary:closed"), ("guard-broken:password-login-success-preserves-ip-failure-trail", "risk:password-login-success-preserves-ip-failure-trail-boundary-broken")),
    "google-login-user-flush-before-binding-one-commit": ("first Google login flushes the user then writes the provider binding in the same commit", ("guard:google-login-user-flush-before-binding-one-commit", "boundary:closed"), ("guard-broken:google-login-user-flush-before-binding-one-commit", "risk:google-login-user-flush-before-binding-one-commit-boundary-broken")),
    "password-change-postcommit-revoke-before-rate-release": ("password rotation performs the post-commit revocation sweep before releasing its rate-limit reservation", ("guard:password-change-postcommit-revoke-before-rate-release", "boundary:closed"), ("guard-broken:password-change-postcommit-revoke-before-rate-release", "risk:password-change-postcommit-revoke-before-rate-release-boundary-broken")),
    "ws-ticket-response-closed-type-bounded-ttl": ("WebSocket ticket responses use the closed ticket type and the configured integer TTL", ("guard:ws-ticket-response-closed-type-bounded-ttl", "boundary:closed"), ("guard-broken:ws-ticket-response-closed-type-bounded-ttl", "risk:ws-ticket-response-closed-type-bounded-ttl-boundary-broken")),
    "allocate-username-normalizes-seed-and-bounds-base": ("generated usernames normalize the seed replace unsafe characters and bound the base before collision retries", ("guard:allocate-username-normalizes-seed-and-bounds-base", "boundary:closed"), ("guard-broken:allocate-username-normalizes-seed-and-bounds-base", "risk:allocate-username-normalizes-seed-and-bounds-base-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model76[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 133A backend invite and authentication boundary",
    )
