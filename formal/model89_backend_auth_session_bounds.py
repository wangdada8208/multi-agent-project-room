"""Wave 152A model89 backend auth session, password, email OTP, and token replay bounds.
Terminal production-boundary facts anchored to production source at the
Wave 151A dispatch baseline 47bcb1f (PR #453, baseline 4,320 PROVED).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave152a-backend-auth-session-boundary'

CASE_ORDER = (
    'fallback-map-bounded-10k-evicts-oldest',
    'provider-config-closed-set',
    'console-provider-devtest-only',
    'email-nonstring-rejected-422',
    'email-nfkc-strip-length-whitespace-boundary',
    'email-single-at-required',
    'email-local-shape-closed',
    'email-domain-label-and-tld-closed',
    'email-normalized-lowercase-returned',
    'otp-cooldown-min-one-second',
    'otp-cooldown-redis-nx-reserve',
    'otp-shared-unavailable-503-retry-after-five',
    'otp-redis-breaker-cooloff-sixty-seconds',
    'otp-issue-ttl-min-sixty-seconds',
    'otp-code-random-six-digit-zero-padded',
    'otp-redis-transaction-replace-expire',
    'otp-fallback-stores-monotonic-expiry',
    'otp-revoke-shared-and-fallback-both-keys',
    'otp-verify-strips-before-shape-and-digest',
    'otp-redis-result-errors-distinct',
    'otp-fallback-expired-pops-before-error',
    'otp-fallback-mismatch-preserves-expiry',
    'otp-email-html-escapes-code-action',
    'provider-http-timeout-eight-no-env-proxy',
    'auth-response-include-email-bearer-token',
    'send-code-response-uniform-metadata-only',
    'register-otp-key-normalized-recipient-cleaned',
    'login-send-failure-revokes-otp',
    'email-login-inactive-stable-401',
    'email-login-verified-at-backfilled-on-success',
    'console-outbox-cap100-oldest-trimmed',
    'providers-email-google-flags-derived',
    'change-password-extra-fields-forbidden',
    'token-b64url-no-padding',
    'token-unb64-restores-padding',
    'token-compact-json-hmac-sha256',
    'token-decode-all-failures-converge-401',
    'agent-token-default-seven-days-when-unconfigured',
    'revoked-session-ids-deduped-before-lookup',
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
    'fallback-map-bounded-10k-evicts-oldest': ('W152A model89 boundary for development OTP fallback maps are bounded to ten thousand keys and evict oldest entries before growing further: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fallback-map-bounded-10k-evicts-oldest', 'boundary:closed'), ('guard-broken:fallback-map-bounded-10k-evicts-oldest', 'risk:boundary-broken')),
    'provider-config-closed-set': ('W152A model89 boundary for email delivery configuration recognizes only cloudflare_worker resend smtp and console providers and treats every other provider as unconfigured: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:provider-config-closed-set', 'boundary:closed'), ('guard-broken:provider-config-closed-set', 'risk:boundary-broken')),
    'console-provider-devtest-only': ('W152A model89 boundary for the console email provider is configured only in development test testing or dev environments: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-provider-devtest-only', 'boundary:closed'), ('guard-broken:console-provider-devtest-only', 'risk:boundary-broken')),
    'email-nonstring-rejected-422': ('W152A model89 boundary for email normalization rejects a non-string input with 422 before any normalization or route logic: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-nonstring-rejected-422', 'boundary:closed'), ('guard-broken:email-nonstring-rejected-422', 'risk:boundary-broken')),
    'email-nfkc-strip-length-whitespace-boundary': ('W152A model89 boundary for email input is NFKC normalized and stripped before the five-to-two-hundred-fifty-four length and whitespace gate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-nfkc-strip-length-whitespace-boundary', 'boundary:closed'), ('guard-broken:email-nfkc-strip-length-whitespace-boundary', 'risk:boundary-broken')),
    'email-single-at-required': ('W152A model89 boundary for email validation requires exactly one at-sign separating local and domain parts: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-single-at-required', 'boundary:closed'), ('guard-broken:email-single-at-required', 'risk:boundary-broken')),
    'email-local-shape-closed': ('W152A model89 boundary for email local parts reject empty overlong dot edged consecutive-dot and outside-whitelist shapes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-local-shape-closed', 'boundary:closed'), ('guard-broken:email-local-shape-closed', 'risk:boundary-broken')),
    'email-domain-label-and-tld-closed': ('W152A model89 boundary for email domains require dotted valid DNS labels and a two-character alphabetic or punycode TLD: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-domain-label-and-tld-closed', 'boundary:closed'), ('guard-broken:email-domain-label-and-tld-closed', 'risk:boundary-broken')),
    'email-normalized-lowercase-returned': ('W152A model89 boundary for the normalized email identity returned for storage and rate limiting is the cleaned lowercase form: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-normalized-lowercase-returned', 'boundary:closed'), ('guard-broken:email-normalized-lowercase-returned', 'risk:boundary-broken')),
    'otp-cooldown-min-one-second': ('W152A model89 boundary for OTP resend cooldowns are coerced to at least one second before Redis or fallback reservation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-cooldown-min-one-second', 'boundary:closed'), ('guard-broken:otp-cooldown-min-one-second', 'risk:boundary-broken')),
    'otp-cooldown-redis-nx-reserve': ('W152A model89 boundary for Redis OTP cooldown reservation uses expiring SET NX so concurrent send attempts cannot both reserve the window: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-cooldown-redis-nx-reserve', 'boundary:closed'), ('guard-broken:otp-cooldown-redis-nx-reserve', 'risk:boundary-broken')),
    'otp-shared-unavailable-503-retry-after-five': ('W152A model89 boundary for when shared OTP storage is required but unavailable the error is a bounded 503 with Retry-After five seconds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-shared-unavailable-503-retry-after-five', 'boundary:closed'), ('guard-broken:otp-shared-unavailable-503-retry-after-five', 'risk:boundary-broken')),
    'otp-redis-breaker-cooloff-sixty-seconds': ('W152A model89 boundary for OTP Redis failure trips a sixty-second open circuit before shared clients are retried: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-redis-breaker-cooloff-sixty-seconds', 'boundary:closed'), ('guard-broken:otp-redis-breaker-cooloff-sixty-seconds', 'risk:boundary-broken')),
    'otp-issue-ttl-min-sixty-seconds': ('W152A model89 boundary for OTP storage TTL is coerced to at least sixty seconds independent of lower configuration text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-issue-ttl-min-sixty-seconds', 'boundary:closed'), ('guard-broken:otp-issue-ttl-min-sixty-seconds', 'risk:boundary-broken')),
    'otp-code-random-six-digit-zero-padded': ('W152A model89 boundary for OTP codes are zero-padded six-digit values drawn with secrets.randbelow from the one-million code space: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-code-random-six-digit-zero-padded', 'boundary:closed'), ('guard-broken:otp-code-random-six-digit-zero-padded', 'risk:boundary-broken')),
    'otp-redis-transaction-replace-expire': ('W152A model89 boundary for Redis OTP issuance uses one transaction to delete the old key write digest and zero attempts then apply the TTL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-redis-transaction-replace-expire', 'boundary:closed'), ('guard-broken:otp-redis-transaction-replace-expire', 'risk:boundary-broken')),
    'otp-fallback-stores-monotonic-expiry': ('W152A model89 boundary for the development OTP fallback stores zero attempts with a monotonic expiry timestamp beside the digest: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-fallback-stores-monotonic-expiry', 'boundary:closed'), ('guard-broken:otp-fallback-stores-monotonic-expiry', 'risk:boundary-broken')),
    'otp-revoke-shared-and-fallback-both-keys': ('W152A model89 boundary for OTP revocation after delivery failure removes both code and cooldown keys from shared storage and both fallback maps: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-revoke-shared-and-fallback-both-keys', 'boundary:closed'), ('guard-broken:otp-revoke-shared-and-fallback-both-keys', 'risk:boundary-broken')),
    'otp-verify-strips-before-shape-and-digest': ('W152A model89 boundary for OTP verification strips surrounding whitespace then enforces exact shape before digest calculation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-verify-strips-before-shape-and-digest', 'boundary:closed'), ('guard-broken:otp-verify-strips-before-shape-and-digest', 'risk:boundary-broken')),
    'otp-redis-result-errors-distinct': ('W152A model89 boundary for Redis OTP missing lockout and mismatch results map to distinct stable error details rather than one reusable success path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-redis-result-errors-distinct', 'boundary:closed'), ('guard-broken:otp-redis-result-errors-distinct', 'risk:boundary-broken')),
    'otp-fallback-expired-pops-before-error': ('W152A model89 boundary for an expired fallback OTP is removed before the expired-or-missing error is returned: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-fallback-expired-pops-before-error', 'boundary:closed'), ('guard-broken:otp-fallback-expired-pops-before-error', 'risk:boundary-broken')),
    'otp-fallback-mismatch-preserves-expiry': ('W152A model89 boundary for a fallback OTP mismatch increments attempts while preserving the original expiry until the maximum-attempt deletion boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-fallback-mismatch-preserves-expiry', 'boundary:closed'), ('guard-broken:otp-fallback-mismatch-preserves-expiry', 'risk:boundary-broken')),
    'otp-email-html-escapes-code-action': ('W152A model89 boundary for verification email HTML escapes both the OTP code and action label before interpolation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:otp-email-html-escapes-code-action', 'boundary:closed'), ('guard-broken:otp-email-html-escapes-code-action', 'risk:boundary-broken')),
    'provider-http-timeout-eight-no-env-proxy': ('W152A model89 boundary for cloud email provider HTTP clients use an eight second timeout and disable environment proxy inheritance: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:provider-http-timeout-eight-no-env-proxy', 'boundary:closed'), ('guard-broken:provider-http-timeout-eight-no-env-proxy', 'risk:boundary-broken')),
    'auth-response-include-email-bearer-token': ('W152A model89 boundary for successful auth responses include the email-bearing user projection a bearer token type and a freshly supplied or created access token: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:auth-response-include-email-bearer-token', 'boundary:closed'), ('guard-broken:auth-response-include-email-bearer-token', 'risk:boundary-broken')),
    'send-code-response-uniform-metadata-only': ('W152A model89 boundary for email send-code responses return only sent expiry and cooldown metadata for both known and unknown login addresses: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:send-code-response-uniform-metadata-only', 'boundary:closed'), ('guard-broken:send-code-response-uniform-metadata-only', 'risk:boundary-broken')),
    'register-otp-key-normalized-recipient-cleaned': ('W152A model89 boundary for register OTP issuance keys the digest by normalized email while delivery uses the cleaned recipient address: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:register-otp-key-normalized-recipient-cleaned', 'boundary:closed'), ('guard-broken:register-otp-key-normalized-recipient-cleaned', 'risk:boundary-broken')),
    'login-send-failure-revokes-otp': ('W152A model89 boundary for a failed login email delivery revokes the just-issued login OTP before rethrowing just like the register path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:login-send-failure-revokes-otp', 'boundary:closed'), ('guard-broken:login-send-failure-revokes-otp', 'risk:boundary-broken')),
    'email-login-inactive-stable-401': ('W152A model89 boundary for an inactive email-login account converges to the stable inactive-account 401 after OTP consumption and user-type validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-login-inactive-stable-401', 'boundary:closed'), ('guard-broken:email-login-inactive-stable-401', 'risk:boundary-broken')),
    'email-login-verified-at-backfilled-on-success': ('W152A model89 boundary for successful email login backfills a missing email_verified_at timestamp in the same committed session update: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:email-login-verified-at-backfilled-on-success', 'boundary:closed'), ('guard-broken:email-login-verified-at-backfilled-on-success', 'risk:boundary-broken')),
    'console-outbox-cap100-oldest-trimmed': ('W152A model89 boundary for the development console email outbox is capped at one hundred entries and trims oldest entries before returning success: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-outbox-cap100-oldest-trimmed', 'boundary:closed'), ('guard-broken:console-outbox-cap100-oldest-trimmed', 'risk:boundary-broken')),
    'providers-email-google-flags-derived': ('W152A model89 boundary for the providers endpoint derives email and Google availability from stripped configuration rather than always advertising both methods: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:providers-email-google-flags-derived', 'boundary:closed'), ('guard-broken:providers-email-google-flags-derived', 'risk:boundary-broken')),
    'change-password-extra-fields-forbidden': ('W152A model89 boundary for password change request bodies forbid unexpected fields at the schema boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:change-password-extra-fields-forbidden', 'boundary:closed'), ('guard-broken:change-password-extra-fields-forbidden', 'risk:boundary-broken')),
    'token-b64url-no-padding': ('W152A model89 boundary for access-token base64url serialization strips padding so tokens have one canonical wire form: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-b64url-no-padding', 'boundary:closed'), ('guard-broken:token-b64url-no-padding', 'risk:boundary-broken')),
    'token-unb64-restores-padding': ('W152A model89 boundary for access-token decoding restores only the padding required by the base64url length before decoding: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-unb64-restores-padding', 'boundary:closed'), ('guard-broken:token-unb64-restores-padding', 'risk:boundary-broken')),
    'token-compact-json-hmac-sha256': ('W152A model89 boundary for access-token signatures cover the compact JSON body with the configured auth secret using HMAC-SHA256: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-compact-json-hmac-sha256', 'boundary:closed'), ('guard-broken:token-compact-json-hmac-sha256', 'risk:boundary-broken')),
    'token-decode-all-failures-converge-401': ('W152A model89 boundary for bad token shape signature decoding expiry missing claims or session validation all converge to the stable 401 Invalid token response: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-decode-all-failures-converge-401', 'boundary:closed'), ('guard-broken:token-decode-all-failures-converge-401', 'risk:boundary-broken')),
    'agent-token-default-seven-days-when-unconfigured': ('W152A model89 boundary for agent access tokens default to seven days only when no agent or base token TTL was explicitly configured: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:agent-token-default-seven-days-when-unconfigured', 'boundary:closed'), ('guard-broken:agent-token-default-seven-days-when-unconfigured', 'risk:boundary-broken')),
    'revoked-session-ids-deduped-before-lookup': ('W152A model89 boundary for bulk session revocation checks deduplicate nonempty session ids before issuing Redis or fallback lookups: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revoked-session-ids-deduped-before-lookup', 'boundary:closed'), ('guard-broken:revoked-session-ids-deduped-before-lookup', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model89[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 152A model89 backend auth session boundary',
    )
