"""Model 47 — Google GIS ID-token verification and bounded JWKS cache boundaries.

Grounding (real source at origin/main a1a9e07, ``backend/app/auth/google_oauth.py``):

- This is Google Identity Services ``id_token`` verification, not an OAuth
  redirect/authorization-code flow.  There is intentionally no redirect state or
  nonce machine in this file.  The real boundary is a bearer JWT verified with
  Google JWKS, exact RS256, audience, issuer, required claims, email
  verification, and normalized identity extraction.
- Credential input must be a nonempty string of at most 8192 characters.  The
  header must parse, use exactly RS256, and carry a nonempty string ``kid``
  before any key parsing or claim acceptance.
- JWKS retrieval fails closed on transport error, non-200 status, malformed
  JSON, non-list/empty keys, and more than 64 keys.  Real ``httpx.Response``
  bodies are bounded at 256 KiB through declared and actual length; test-double
  payloads are bounded by serialized size before keys are accepted.
- The cache is scoped to the configured JWKS URL and six-hour TTL.  An unknown
  ``kid`` permits one forced refresh only outside the 60 second cooldown;
  otherwise verification fails with 401.
- ``jwt.decode`` is pinned to RS256, configured audience, Google issuer pair,
  30 seconds leeway, and required ``exp/sub/aud/iss`` claims.  Claim extraction
  then requires a nonempty bounded sub, ``email_verified is True``, and a valid
  normalized email.  Picture is retained only for HTTPS URLs of at most 512
  characters; display names are normalized and capped at 128 characters.

Finite scope: cryptographic success is represented as an atomic decode result;
the model does not reimplement RSA.  It models the ordering, exact parameters,
fail-closed branches, cache shape, and claim predicates that the real code owns.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

GOOGLE_MODEL = "google-gis-idtoken-jwks-and-claim-boundary"

GoogleMutation = Literal[
    "none",
    "invalid-credential-accepted",
    "algallowlist-expanded",
    "jwks-invalid-accepted",
    "jwks-byte-limit-removed",
    "jwks-key-limit-removed",
    "cache-never-expires",
    "stale-unknown-key-accepted",
    "audience-issuer-unchecked",
    "required-claims-relaxed",
    "email-verified-truthy-accepted",
    "picture-policy-broken",
]

MAX_CREDENTIAL_CHARS = 8192
MAX_JWKS_BYTES = 256 * 1024
MAX_JWKS_KEYS = 64

GOOGLE_SCENARIOS = (
    "valid_cached_hit",
    "valid_fresh_fetch",
    "unconfigured",
    "credential_empty",
    "credential_nonstring",
    "credential_oversized",
    "malformed_header",
    "alg_hs256",
    "missing_kid",
    "jwks_fetch_error",
    "jwks_status500",
    "jwks_declared_oversize",
    "jwks_body_oversize",
    "jwks_fake_oversize",
    "jwks_invalid_json",
    "jwks_keys_not_list",
    "jwks_keys_65",
    "jwks_keys_empty",
    "jwks_no_valid_kid",
    "cache_expired_refresh",
    "cache_url_changed_refresh",
    "unknown_kid_refresh_success",
    "unknown_kid_cooldown",
    "unknown_kid_after_refresh",
    "bad_jwk",
    "token_expired",
    "wrong_audience",
    "wrong_issuer",
    "missing_required_claim",
    "missing_sub",
    "sub_too_long",
    "email_verified_false",
    "email_verified_string_true",
    "email_invalid",
    "valid_picture_http_dropped",
    "valid_picture_too_long_dropped",
)

JWKS_STRUCTURAL_FAILURES = {
    "jwks_fetch_error",
    "jwks_status500",
    "jwks_invalid_json",
    "jwks_keys_not_list",
    "jwks_keys_empty",
    "jwks_no_valid_kid",
}
JWKS_BYTE_FAILURES = {"jwks_declared_oversize", "jwks_body_oversize", "jwks_fake_oversize"}
TOKEN_DECODE_FAILURES = {"token_expired", "wrong_audience", "wrong_issuer", "missing_required_claim"}
CLAIM_SUB_FAILURES = {"missing_sub", "sub_too_long"}
EMAIL_VERIFIED_FAILURES = {"email_verified_false", "email_verified_string_true"}
CACHE_MISS_REFRESH_SCENARIOS = {"cache_expired_refresh", "cache_url_changed_refresh"}
UNKNOWN_KID_SCENARIOS = {"unknown_kid_refresh_success", "unknown_kid_cooldown", "unknown_kid_after_refresh"}
BAD_PICTURE_SCENARIOS = {"valid_picture_http_dropped", "valid_picture_too_long_dropped"}


@dataclass(frozen=True)
class GoogleState:
    scenario: str
    stage: str = "config"  # config / credential / header / key / fetch / post-fetch-key / jwk / decode / claims / terminal
    terminal: bool = False
    accepted: bool = False
    error_status: int = 0
    error_kind: str = ""
    fetch_count: int = 0
    cache_hit: bool = False
    cache_refresh: bool = False
    forced_refresh_count: int = 0
    jwks_bytes: int = 0
    jwks_keys: int = 0
    jwks_cached: bool = False
    key_source: str = ""  # cache / fetch / forced-fetch / stale
    decode_attempted: bool = False
    decode_rs256_only: bool = False
    decode_audience_bound: bool = False
    decode_issuer_bound: bool = False
    decode_required_exact: bool = False
    decode_leeway_30: bool = False
    identity_picture: str = ""
    display_name_len: int = 0


GOOGLE_INITIAL = tuple(GoogleState(scenario) for scenario in GOOGLE_SCENARIOS)


def _google_terminal(state: GoogleState, *, accepted: bool, status: int = 0, kind: str = "", **updates) -> GoogleState:
    return replace(
        state,
        stage="terminal",
        terminal=True,
        accepted=accepted,
        error_status=status,
        error_kind=kind,
        **updates,
    )


def _reject(state: GoogleState, status: int, kind: str, **updates) -> GoogleState:
    return _google_terminal(state, accepted=False, status=status, kind=kind, **updates)


def _fetch_key_count(scenario: str) -> int:
    return 65 if scenario == "jwks_keys_65" else 0 if scenario in {"jwks_keys_empty", "jwks_no_valid_kid"} else 2


def _fetch_bytes(scenario: str) -> int:
    return MAX_JWKS_BYTES + 1 if scenario in JWKS_BYTE_FAILURES else 4096


def _fetch_valid_after_mutation(scenario: str, mutation: GoogleMutation) -> bool:
    if scenario in JWKS_BYTE_FAILURES:
        return mutation == "jwks-byte-limit-removed"
    if scenario == "jwks_keys_65":
        return mutation == "jwks-key-limit-removed"
    if scenario in JWKS_STRUCTURAL_FAILURES:
        return mutation == "jwks-invalid-accepted" and scenario != "jwks_fetch_error"
    return True


def _key_present_after_fetch(scenario: str) -> bool:
    if scenario == "unknown_kid_after_refresh":
        return False
    if scenario in {"jwks_keys_empty", "jwks_no_valid_kid"}:
        return False
    return True


def _google_steps(state: GoogleState, mutation: GoogleMutation) -> Iterable[tuple[str, GoogleState]]:
    if state.terminal:
        return

    scenario = state.scenario
    if state.stage == "config":
        if scenario == "unconfigured":
            yield "missing Google client configuration fails closed with 503 before credential or network work", _reject(
                state,
                503,
                "unconfigured",
            )
            return
        yield "a configured Google client ID reaches credential boundary validation", replace(state, stage="credential")
        return

    if state.stage == "credential":
        invalid = scenario in {"credential_empty", "credential_nonstring", "credential_oversized"}
        if invalid and mutation != "invalid-credential-accepted":
            yield "empty non-string or over-8192-character credentials fail with 401 before JWT parsing", _reject(
                state,
                401,
                "invalid-credential",
            )
            return
        action = "a nonempty bounded string credential reaches unverified header parsing"
        if invalid:
            action = "mutation: an invalid credential is accepted at the boundary"
        yield action, replace(state, stage="header")
        return

    if state.stage == "header":
        if scenario == "malformed_header":
            yield "an unparseable JWT header fails with 401 before key lookup", _reject(state, 401, "malformed-header")
            return
        if scenario == "missing_kid":
            yield "a missing or non-string kid fails with 401 before key lookup", _reject(state, 401, "missing-kid")
            return
        if scenario == "alg_hs256" and mutation != "algallowlist-expanded":
            yield "any header algorithm other than RS256 fails before key lookup", _reject(state, 401, "wrong-alg")
            return
        action = "the header uses exactly RS256 and carries a nonempty kid"
        if scenario == "alg_hs256":
            action = "mutation: HS256 is admitted by the header algorithm gate"
        yield action, replace(state, stage="key")
        return

    if state.stage == "key":
        if scenario == "valid_cached_hit" or (mutation == "cache-never-expires" and scenario in CACHE_MISS_REFRESH_SCENARIOS):
            action = "a URL-scoped unexpired cache hit supplies the kid without a network fetch"
            if scenario in CACHE_MISS_REFRESH_SCENARIOS:
                action = "mutation: expired or URL-mismatched cache entries are treated as fresh"
            yield action, replace(state, stage="jwk", cache_hit=True, key_source="cache")
            return
        if scenario in UNKNOWN_KID_SCENARIOS:
            if mutation == "stale-unknown-key-accepted":
                yield "mutation: an unknown kid is accepted from stale cached key material", replace(
                    state,
                    stage="jwk",
                    cache_hit=True,
                    key_source="stale",
                )
                return
            if scenario == "unknown_kid_cooldown":
                yield "inside the forced-refresh cooldown an unknown kid fails with 401 without another fetch", _reject(
                    state,
                    401,
                    "unknown-kid",
                )
                return
            yield "an unknown kid outside cooldown triggers exactly one forced JWKS refresh", replace(
                state,
                stage="fetch",
                forced_refresh_count=1,
            )
            return
        yield "an empty expired or URL-mismatched cache fetches fresh JWKS before key selection", replace(
            state,
            stage="fetch",
            cache_refresh=scenario in CACHE_MISS_REFRESH_SCENARIOS,
        )
        return

    if state.stage == "fetch":
        if not _fetch_valid_after_mutation(scenario, mutation):
            status = 503
            kind = "jwks-fetch" if scenario in {"jwks_fetch_error", "jwks_status500"} else "jwks-format"
            if scenario in JWKS_BYTE_FAILURES:
                kind = "jwks-oversize"
            elif scenario == "jwks_keys_65":
                kind = "jwks-too-many-keys"
            yield "the JWKS response fails closed before any trust-anchor key is accepted", _reject(
                state,
                status,
                kind,
                fetch_count=state.fetch_count + 1,
                jwks_bytes=_fetch_bytes(scenario),
                jwks_keys=_fetch_key_count(scenario),
            )
            return
        action = "a bounded well-formed JWKS document is mapped by nonempty kid and cached with its URL and TTL"
        if scenario in JWKS_BYTE_FAILURES:
            action = "mutation: an over-256KiB JWKS document is accepted"
        elif scenario == "jwks_keys_65":
            action = "mutation: a JWKS document with 65 keys is accepted"
        elif scenario in JWKS_STRUCTURAL_FAILURES:
            action = "mutation: a malformed or empty JWKS document is accepted"
        yield action, replace(
            state,
            stage="post-fetch-key",
            fetch_count=state.fetch_count + 1,
            jwks_bytes=_fetch_bytes(scenario),
            jwks_keys=_fetch_key_count(scenario),
            jwks_cached=True,
            key_source="forced-fetch" if state.forced_refresh_count else "fetch",
        )
        return

    if state.stage == "post-fetch-key":
        if not _key_present_after_fetch(scenario):
            yield "the kid remains unknown after refresh and verification fails with 401", _reject(
                state,
                401,
                "unknown-kid",
            )
            return
        yield "the refreshed JWKS contains the requested kid", replace(state, stage="jwk")
        return

    if state.stage == "jwk":
        if scenario == "bad_jwk":
            yield "an unparseable RSA JWK fails with 401 before token decode", _reject(state, 401, "bad-jwk")
            return
        yield "the selected JWK parses as RSA public key material", replace(state, stage="decode")
        return

    if state.stage == "decode":
        decode_state = replace(
            state,
            decode_attempted=True,
            decode_rs256_only=True,
            decode_audience_bound=True,
            decode_issuer_bound=True,
            decode_required_exact=mutation != "required-claims-relaxed",
            decode_leeway_30=True,
        )
        if scenario in TOKEN_DECODE_FAILURES:
            bypass = (
                mutation == "audience-issuer-unchecked" and scenario in {"wrong_audience", "wrong_issuer"}
            ) or (
                mutation == "required-claims-relaxed" and scenario == "missing_required_claim"
            )
            if not bypass:
                yield "expiry audience issuer signature and required-claim failures reject with 401", _reject(
                    decode_state,
                    401,
                    "invalid-token",
                )
                return
            action = "mutation: wrong audience/issuer or missing required claims are accepted at decode"
            yield action, replace(decode_state, stage="claims")
            return
        yield "jwt.decode is pinned to RS256 exact audience Google issuers required claims and 30 seconds leeway", replace(
            decode_state,
            stage="claims",
        )
        return

    if state.stage == "claims":
        if scenario in CLAIM_SUB_FAILURES and mutation != "required-claims-relaxed":
            yield "missing empty or overlong sub claims fail with 401", _reject(state, 401, "bad-sub")
            return
        if scenario in EMAIL_VERIFIED_FAILURES and mutation != "email-verified-truthy-accepted":
            yield "email_verified must be exactly boolean true", _reject(state, 401, "email-unverified")
            return
        if scenario == "email_invalid":
            yield "an invalid or unnormalized email claim fails with 401", _reject(state, 401, "bad-email")
            return
        bad_picture = scenario in BAD_PICTURE_SCENARIOS
        picture = ""
        if bad_picture and mutation == "picture-policy-broken":
            picture = "unsafe-picture"
        action = "verified claims are normalized; non-HTTPS or overlong picture URLs are dropped"
        if picture:
            action = "mutation: a non-HTTPS or overlong picture URL is retained"
        yield action, _google_terminal(
            state,
            accepted=True,
            identity_picture=picture,
            display_name_len=128 if scenario == "valid_picture_too_long_dropped" else 12,
        )


def configuration_credential_and_malformed_header_fail_before_fetch_or_decode(state: GoogleState) -> bool:
    if state.scenario in {"unconfigured", "credential_empty", "credential_nonstring", "credential_oversized", "malformed_header"}:
        return not state.accepted and state.fetch_count == 0 and not state.decode_attempted
    return True


def only_rs256_headers_with_nonempty_kid_reach_key_use(state: GoogleState) -> bool:
    if state.scenario in {"alg_hs256", "missing_kid"} and state.terminal:
        return not state.accepted and state.error_status == 401 and state.fetch_count == 0 and not state.decode_attempted
    return True


def jwks_transport_status_and_shape_fail_closed(state: GoogleState) -> bool:
    if state.scenario in JWKS_STRUCTURAL_FAILURES and state.terminal:
        return not state.accepted and state.error_status in {401, 503} and not state.decode_attempted
    return True


def jwks_documents_never_exceed_256kib_before_key_acceptance(state: GoogleState) -> bool:
    if state.scenario in JWKS_BYTE_FAILURES:
        return not state.accepted and not state.jwks_cached and not state.decode_attempted
    if state.jwks_cached:
        return state.jwks_bytes <= MAX_JWKS_BYTES
    return True


def jwks_key_lists_are_nonempty_and_never_exceed_64_keys(state: GoogleState) -> bool:
    if state.scenario in {"jwks_keys_65", "jwks_keys_empty", "jwks_no_valid_kid"}:
        return not state.accepted and not state.decode_attempted
    if state.jwks_cached:
        return 1 <= state.jwks_keys <= MAX_JWKS_KEYS
    return True


def cache_is_url_and_ttl_scoped_and_unknown_kids_fail_after_one_cooled_refresh(state: GoogleState) -> bool:
    if state.scenario in CACHE_MISS_REFRESH_SCENARIOS:
        return state.cache_refresh or not state.terminal
    if state.scenario == "unknown_kid_cooldown" and state.terminal:
        return not state.accepted and state.forced_refresh_count == 0 and state.fetch_count == 0
    if state.scenario == "unknown_kid_after_refresh" and state.terminal:
        return not state.accepted and state.forced_refresh_count == 1 and state.fetch_count == 1
    if state.scenario == "valid_cached_hit" and state.terminal:
        return state.cache_hit and state.fetch_count == 0
    return True


def jwt_decode_uses_exact_rs256_audience_issuer_required_claims_and_leeway(state: GoogleState) -> bool:
    if not state.decode_attempted:
        return True
    return (
        state.decode_rs256_only
        and state.decode_audience_bound
        and state.decode_issuer_bound
        and state.decode_required_exact
        and state.decode_leeway_30
    )


def expired_wrong_audience_wrong_issuer_and_missing_claim_tokens_fail_closed(state: GoogleState) -> bool:
    if state.scenario in TOKEN_DECODE_FAILURES and state.terminal:
        return not state.accepted and state.error_status == 401
    return True


def identity_claims_require_valid_sub_exact_email_verified_and_valid_email(state: GoogleState) -> bool:
    if state.scenario in CLAIM_SUB_FAILURES | EMAIL_VERIFIED_FAILURES | {"email_invalid"} and state.terminal:
        return not state.accepted and state.error_status == 401
    return True


def picture_and_display_name_are_constrained_before_identity_use(state: GoogleState) -> bool:
    if not state.accepted:
        return True
    if state.scenario in BAD_PICTURE_SCENARIOS:
        return state.identity_picture == ""
    return state.display_name_len <= 128


def fmt_google(state: GoogleState) -> str:
    return (
        f"google[{state.scenario}, stage={state.stage}, accepted={state.accepted}, err={state.error_status}/{state.error_kind}, "
        f"fetch={state.fetch_count}, cacheHit={state.cache_hit}, refresh={state.cache_refresh}, forced={state.forced_refresh_count}, "
        f"jwks={state.jwks_bytes}/{state.jwks_keys}, decode={state.decode_attempted}, pic={state.identity_picture}]"
    )


def _google_check(invariant: str, predicate, mutation: GoogleMutation = "none"):
    return bfs_check(
        model=GOOGLE_MODEL if mutation == "none" else f"{GOOGLE_MODEL}/{mutation}",
        invariant=invariant,
        initial=GOOGLE_INITIAL,
        successors=lambda state: _google_steps(state, mutation),
        holds=predicate,
    )


GOOGLE_SPECS = (
    ("configuration credential and malformed header fail before fetch or decode", configuration_credential_and_malformed_header_fail_before_fetch_or_decode),
    ("only RS256 headers with nonempty kid reach key use", only_rs256_headers_with_nonempty_kid_reach_key_use),
    ("JWKS transport status and shape fail closed", jwks_transport_status_and_shape_fail_closed),
    ("JWKS documents never exceed 256 KiB before key acceptance", jwks_documents_never_exceed_256kib_before_key_acceptance),
    ("JWKS key lists are nonempty and never exceed 64 keys", jwks_key_lists_are_nonempty_and_never_exceed_64_keys),
    ("cache is URL/TTL scoped and unknown kids fail after one cooled refresh", cache_is_url_and_ttl_scoped_and_unknown_kids_fail_after_one_cooled_refresh),
    ("JWT decode uses exact RS256 audience issuer required claims and leeway", jwt_decode_uses_exact_rs256_audience_issuer_required_claims_and_leeway),
    ("expired wrong-audience wrong-issuer and missing-claim tokens fail closed", expired_wrong_audience_wrong_issuer_and_missing_claim_tokens_fail_closed),
    ("identity claims require valid sub exact email_verified and valid email", identity_claims_require_valid_sub_exact_email_verified_and_valid_email),
    ("picture and display name are constrained before identity use", picture_and_display_name_are_constrained_before_identity_use),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_google_check(name, predicate), fmt_google, "proved") for name, predicate in GOOGLE_SPECS]

    variants = (
        ("invalid-credential-accepted", "mutation accepting invalid credentials reaches key or decode work", configuration_credential_and_malformed_header_fail_before_fetch_or_decode),
        ("algallowlist-expanded", "mutation admitting HS256 bypasses the exact RS256 header gate", only_rs256_headers_with_nonempty_kid_reach_key_use),
        ("jwks-invalid-accepted", "mutation accepting malformed JWKS trust anchors breaks fail-closed key loading", jwks_transport_status_and_shape_fail_closed),
        ("jwks-byte-limit-removed", "mutation accepting over-256KiB JWKS documents violates the trust-anchor byte bound", jwks_documents_never_exceed_256kib_before_key_acceptance),
        ("jwks-key-limit-removed", "mutation accepting 65 JWKS keys violates the key-count bound", jwks_key_lists_are_nonempty_and_never_exceed_64_keys),
        ("cache-never-expires", "mutation treating expired or URL-mismatched JWKS cache entries as fresh breaks cache scoping", cache_is_url_and_ttl_scoped_and_unknown_kids_fail_after_one_cooled_refresh),
        ("stale-unknown-key-accepted", "mutation accepting a stale unknown kid bypasses forced refresh failure", cache_is_url_and_ttl_scoped_and_unknown_kids_fail_after_one_cooled_refresh),
        ("required-claims-relaxed", "mutation relaxing required claims breaks the exact decode contract", jwt_decode_uses_exact_rs256_audience_issuer_required_claims_and_leeway),
        ("audience-issuer-unchecked", "mutation accepting wrong audience or issuer violates token validation", expired_wrong_audience_wrong_issuer_and_missing_claim_tokens_fail_closed),
        ("email-verified-truthy-accepted", "mutation accepting non-boolean email_verified breaks identity claim validation", identity_claims_require_valid_sub_exact_email_verified_and_valid_email),
        ("picture-policy-broken", "mutation retaining unsafe picture URLs breaks identity output hygiene", picture_and_display_name_are_constrained_before_identity_use),
    )
    return [(_google_check(invariant, predicate, mutation), fmt_google, "counterexample") for mutation, invariant, predicate in variants]
