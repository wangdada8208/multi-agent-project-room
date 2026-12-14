"""Wave 158A model95 backend Google auth, agent metadata, file upload, and merged permission boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 157A PR #465 baseline 5,136 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave158a-backend153b-auth-agent-files-boundary'

CASE_ORDER = (
    'google-issuers-exact',
    'jwks-cache-ttl-6h',
    'jwks-forced-refresh-cooldown-60',
    'jwks-bytes-256k-keys64',
    'claim-categories-exact',
    'picture-forbidden-chars-exact',
    'claim-text-no-whitespace-or-forbidden',
    'machine-claim-exact-no-strip',
    'transport-credential-exact-no-strip',
    'jwks-client-timeout-proxy-no-trustenv',
    'jwks-fetch-and-http-errors-503',
    'jwks-declared-and-body-caps',
    'jwks-test-double-estimated-cap',
    'jwks-keys-list-max64-nonempty-kid',
    'jwks-cache-url-keys-expiry',
    'jwks-cache-mismatch-expiry-refetch',
    'jwks-kid-hit-before-forced-refresh',
    'forced-refresh-once-per-cooldown',
    'unknown-kid-401',
    'client-id-required-first',
    'credential-exact-8192-no-strip',
    'alg-rs256-kid-required',
    'jwt-verify-audience-issuer-leeway-required',
    'jwt-errors-collapsed-401',
    'subject-exact-255-no-strip',
    'subject-clean-no-space-control',
    'email-verified-true-normalized',
    'display-name-picture-safe-bounds',
    'google-credential-wire-10-8192',
    'google-rate-limit-before-verify',
    'google-unconfigured-503-before-verify',
    'google-link-query-exact-provider-subject',
    'google-linked-user-human-active',
    'google-existing-email-type-active-verified',
    'google-no-second-provider-binding',
    'google-binding-row-exact-subject-email',
    'google-new-user-human-verified-passwordless',
    'google-flush-user-before-link',
    'google-concurrent-winner-exact-subject',
    'google-success-releases-reservation',
    'agent-register-schema-list-caps',
    'agent-capability-entry-1-128',
    'agent-skill-validator-delegates-service',
    'agent-skill-json-finite-compact-1024',
    'agent-route-default-local-url',
    'agent-route-preauthorized-once',
    'registration-url-local-or-policy-safe-error',
    'skill-nonfinite-rejected-before-serialization',
    'skill-unserializable-rejected-valueerror',
    'register-revalidates-skills-before-select',
    'agent-authorize-postgres-rowlock-populate',
    'agent-name-comparison-exact-and-unique',
    'discovered-card-nonobject-skills-empty',
    'discovered-nonfinite-skills-empty',
    'discovery-probe-paths-order',
    'discovery-upsert-exact-name-url',
    'discovery-old-name-urls-deactivated',
    'room-storage-id-shape',
    'hub-access-role-before-transport',
    'list-files-page-limit-plus-one-hasmore',
    'upload-member-role-before-transport',
    'filename-sanitized-and-bounded',
    'upload-temp-write-bounded-recheck',
    'upload-commit-failure-unlinks-temp',
    'download-room-pin-and-symlink-canonical',
    'room-access-single-outerjoin-user-scoped',
    'permission-role-hierarchy-and-transient-room',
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
    'google-issuers-exact': ('W158A model95 boundary for Google identity verification accepts exactly the two issuer spellings accounts.google.com with and without the HTTPS scheme: the anchored production guard preserves the modeled boundary', ('guard:google-issuers-exact', 'boundary:closed'), ('guard-broken:google-issuers-exact', 'risk:boundary-broken')),
    'jwks-cache-ttl-6h': ('W158A model95 boundary for the Google JWKS cache lifetime is exactly six hours: the anchored production guard preserves the modeled boundary', ('guard:jwks-cache-ttl-6h', 'boundary:closed'), ('guard-broken:jwks-cache-ttl-6h', 'risk:boundary-broken')),
    'jwks-forced-refresh-cooldown-60': ('W158A model95 boundary for forced Google JWKS refreshes are cooled down for exactly sixty seconds: the anchored production guard preserves the modeled boundary', ('guard:jwks-forced-refresh-cooldown-60', 'boundary:closed'), ('guard-broken:jwks-forced-refresh-cooldown-60', 'risk:boundary-broken')),
    'jwks-bytes-256k-keys64': ('W158A model95 boundary for the Google trust-anchor document is bounded to two hundred fifty-six KiB and sixty-four keys: the anchored production guard preserves the modeled boundary', ('guard:jwks-bytes-256k-keys64', 'boundary:closed'), ('guard-broken:jwks-bytes-256k-keys64', 'risk:boundary-broken')),
    'claim-categories-exact': ('W158A model95 boundary for Google machine claims forbid exactly the Unicode control format surrogate and line-or-paragraph separator categories: the anchored production guard preserves the modeled boundary', ('guard:claim-categories-exact', 'boundary:closed'), ('guard-broken:claim-categories-exact', 'risk:boundary-broken')),
    'picture-forbidden-chars-exact': ('W158A model95 boundary for Google picture URLs forbid quotes angle brackets backslash and backtick characters: the anchored production guard preserves the modeled boundary', ('guard:picture-forbidden-chars-exact', 'boundary:closed'), ('guard-broken:picture-forbidden-chars-exact', 'risk:boundary-broken')),
    'claim-text-no-whitespace-or-forbidden': ('W158A model95 boundary for clean Google claims contain no whitespace or forbidden Unicode category characters: the anchored production guard preserves the modeled boundary', ('guard:claim-text-no-whitespace-or-forbidden', 'boundary:closed'), ('guard-broken:claim-text-no-whitespace-or-forbidden', 'risk:boundary-broken')),
    'machine-claim-exact-no-strip': ('W158A model95 boundary for a Google machine claim must already be nonempty bounded exact text and is never stripped into equality: the anchored production guard preserves the modeled boundary', ('guard:machine-claim-exact-no-strip', 'boundary:closed'), ('guard-broken:machine-claim-exact-no-strip', 'risk:boundary-broken')),
    'transport-credential-exact-no-strip': ('W158A model95 boundary for a Google credential must already be nonempty bounded exact transport text and padding is rejected rather than trimmed: the anchored production guard preserves the modeled boundary', ('guard:transport-credential-exact-no-strip', 'boundary:closed'), ('guard-broken:transport-credential-exact-no-strip', 'risk:boundary-broken')),
    'jwks-client-timeout-proxy-no-trustenv': ('W158A model95 boundary for Google JWKS retrieval uses a five-second timeout explicit proxy selection and disables environment trust: the anchored production guard preserves the modeled boundary', ('guard:jwks-client-timeout-proxy-no-trustenv', 'boundary:closed'), ('guard-broken:jwks-client-timeout-proxy-no-trustenv', 'risk:boundary-broken')),
    'jwks-fetch-and-http-errors-503': ('W158A model95 boundary for Google JWKS network and non-200 failures collapse to a safe 503 without leaking transport details: the anchored production guard preserves the modeled boundary', ('guard:jwks-fetch-and-http-errors-503', 'boundary:closed'), ('guard-broken:jwks-fetch-and-http-errors-503', 'risk:boundary-broken')),
    'jwks-declared-and-body-caps': ('W158A model95 boundary for real Google JWKS responses enforce both declared and actual byte ceilings before JSON materialization: the anchored production guard preserves the modeled boundary', ('guard:jwks-declared-and-body-caps', 'boundary:closed'), ('guard-broken:jwks-declared-and-body-caps', 'risk:boundary-broken')),
    'jwks-test-double-estimated-cap': ('W158A model95 boundary for non-httpx JWKS test doubles are accepted only after their serialized JSON payload is size-estimated under the same ceiling: the anchored production guard preserves the modeled boundary', ('guard:jwks-test-double-estimated-cap', 'boundary:closed'), ('guard-broken:jwks-test-double-estimated-cap', 'risk:boundary-broken')),
    'jwks-keys-list-max64-nonempty-kid': ('W158A model95 boundary for the Google JWKS payload must be an object with a bounded key list and only nonempty string key ids are cached: the anchored production guard preserves the modeled boundary', ('guard:jwks-keys-list-max64-nonempty-kid', 'boundary:closed'), ('guard-broken:jwks-keys-list-max64-nonempty-kid', 'risk:boundary-broken')),
    'jwks-cache-url-keys-expiry': ('W158A model95 boundary for successful Google JWKS retrieval writes the cached URL key map and expiry from the same fetched document: the anchored production guard preserves the modeled boundary', ('guard:jwks-cache-url-keys-expiry', 'boundary:closed'), ('guard-broken:jwks-cache-url-keys-expiry', 'risk:boundary-broken')),
    'jwks-cache-mismatch-expiry-refetch': ('W158A model95 boundary for a Google JWKS cache URL mismatch malformed cache or expired entry forces a fetch before key lookup: the anchored production guard preserves the modeled boundary', ('guard:jwks-cache-mismatch-expiry-refetch', 'boundary:closed'), ('guard-broken:jwks-cache-mismatch-expiry-refetch', 'risk:boundary-broken')),
    'jwks-kid-hit-before-forced-refresh': ('W158A model95 boundary for a cached Google key id hit returns before any forced refresh work: the anchored production guard preserves the modeled boundary', ('guard:jwks-kid-hit-before-forced-refresh', 'boundary:closed'), ('guard-broken:jwks-kid-hit-before-forced-refresh', 'risk:boundary-broken')),
    'forced-refresh-once-per-cooldown': ('W158A model95 boundary for an unknown Google key id causes at most one forced JWKS refresh inside the cooldown window: the anchored production guard preserves the modeled boundary', ('guard:forced-refresh-once-per-cooldown', 'boundary:closed'), ('guard-broken:forced-refresh-once-per-cooldown', 'risk:boundary-broken')),
    'unknown-kid-401': ('W158A model95 boundary for a Google token signed by an unrecognized key id fails authentication with 401: the anchored production guard preserves the modeled boundary', ('guard:unknown-kid-401', 'boundary:closed'), ('guard-broken:unknown-kid-401', 'risk:boundary-broken')),
    'client-id-required-first': ('W158A model95 boundary for Google token verification fails closed as unconfigured before credential validation when no client id exists: the anchored production guard preserves the modeled boundary', ('guard:client-id-required-first', 'boundary:closed'), ('guard-broken:client-id-required-first', 'risk:boundary-broken')),
    'credential-exact-8192-no-strip': ('W158A model95 boundary for the Google credential is bounded to eight thousand one hundred ninety-two exact characters and the untrimmed token is verified: the anchored production guard preserves the modeled boundary', ('guard:credential-exact-8192-no-strip', 'boundary:closed'), ('guard-broken:credential-exact-8192-no-strip', 'risk:boundary-broken')),
    'alg-rs256-kid-required': ('W158A model95 boundary for Google verification requires the exact RS256 algorithm and a nonempty string key id: the anchored production guard preserves the modeled boundary', ('guard:alg-rs256-kid-required', 'boundary:closed'), ('guard-broken:alg-rs256-kid-required', 'risk:boundary-broken')),
    'jwt-verify-audience-issuer-leeway-required': ('W158A model95 boundary for Google ID token verification binds the configured audience exact issuer set thirty-second leeway and required expiry subject audience issuer claims: the anchored production guard preserves the modeled boundary', ('guard:jwt-verify-audience-issuer-leeway-required', 'boundary:closed'), ('guard-broken:jwt-verify-audience-issuer-leeway-required', 'risk:boundary-broken')),
    'jwt-errors-collapsed-401': ('W158A model95 boundary for expired or invalid Google tokens collapse to authentication failure without accepting the claims: the anchored production guard preserves the modeled boundary', ('guard:jwt-errors-collapsed-401', 'boundary:closed'), ('guard-broken:jwt-errors-collapsed-401', 'risk:boundary-broken')),
    'subject-exact-255-no-strip': ('W158A model95 boundary for the verified Google subject must be nonempty exact untrimmed machine text within two hundred fifty-five characters: the anchored production guard preserves the modeled boundary', ('guard:subject-exact-255-no-strip', 'boundary:closed'), ('guard-broken:subject-exact-255-no-strip', 'risk:boundary-broken')),
    'subject-clean-no-space-control': ('W158A model95 boundary for a Google subject containing whitespace control format surrogate or separator characters is refused outright: the anchored production guard preserves the modeled boundary', ('guard:subject-clean-no-space-control', 'boundary:closed'), ('guard-broken:subject-clean-no-space-control', 'risk:boundary-broken')),
    'email-verified-true-normalized': ('W158A model95 boundary for Google login requires a literally true verified-email claim and then normalizes the email through the exact email validator: the anchored production guard preserves the modeled boundary', ('guard:email-verified-true-normalized', 'boundary:closed'), ('guard-broken:email-verified-true-normalized', 'risk:boundary-broken')),
    'display-name-picture-safe-bounds': ('W158A model95 boundary for Google display names are visibility-normalized and capped while pictures are optional HTTPS bounded clean URLs: the anchored production guard preserves the modeled boundary', ('guard:display-name-picture-safe-bounds', 'boundary:closed'), ('guard-broken:display-name-picture-safe-bounds', 'risk:boundary-broken')),
    'google-credential-wire-10-8192': ('W158A model95 boundary for the Google login wire schema bounds credentials to ten through eight thousand one hundred ninety-two characters: the anchored production guard preserves the modeled boundary', ('guard:google-credential-wire-10-8192', 'boundary:closed'), ('guard-broken:google-credential-wire-10-8192', 'risk:boundary-broken')),
    'google-rate-limit-before-verify': ('W158A model95 boundary for Google login reserves rate-limit capacity before verifying the credential: the anchored production guard preserves the modeled boundary', ('guard:google-rate-limit-before-verify', 'boundary:closed'), ('guard-broken:google-rate-limit-before-verify', 'risk:boundary-broken')),
    'google-unconfigured-503-before-verify': ('W158A model95 boundary for an unconfigured Google client id returns 503 before token verification: the anchored production guard preserves the modeled boundary', ('guard:google-unconfigured-503-before-verify', 'boundary:closed'), ('guard-broken:google-unconfigured-503-before-verify', 'risk:boundary-broken')),
    'google-link-query-exact-provider-subject': ('W158A model95 boundary for Google account lookup matches the exact provider and verified subject with no normalization or wildcarding: the anchored production guard preserves the modeled boundary', ('guard:google-link-query-exact-provider-subject', 'boundary:closed'), ('guard-broken:google-link-query-exact-provider-subject', 'risk:boundary-broken')),
    'google-linked-user-human-active': ('W158A model95 boundary for an existing Google link may log in only a present active human user: the anchored production guard preserves the modeled boundary', ('guard:google-linked-user-human-active', 'boundary:closed'), ('guard-broken:google-linked-user-human-active', 'risk:boundary-broken')),
    'google-existing-email-type-active-verified': ('W158A model95 boundary for automatic Google binding to an email-matched local account requires a human active locally verified account: the anchored production guard preserves the modeled boundary', ('guard:google-existing-email-type-active-verified', 'boundary:closed'), ('guard-broken:google-existing-email-type-active-verified', 'risk:boundary-broken')),
    'google-no-second-provider-binding': ('W158A model95 boundary for a local account that already has a Google binding cannot be bound to another Google subject: the anchored production guard preserves the modeled boundary', ('guard:google-no-second-provider-binding', 'boundary:closed'), ('guard-broken:google-no-second-provider-binding', 'risk:boundary-broken')),
    'google-binding-row-exact-subject-email': ('W158A model95 boundary for the Google binding row stores the exact verified subject and provider email for the target local user: the anchored production guard preserves the modeled boundary', ('guard:google-binding-row-exact-subject-email', 'boundary:closed'), ('guard-broken:google-binding-row-exact-subject-email', 'risk:boundary-broken')),
    'google-new-user-human-verified-passwordless': ('W158A model95 boundary for a first-time Google login creates a human email-verified passwordless local user: the anchored production guard preserves the modeled boundary', ('guard:google-new-user-human-verified-passwordless', 'boundary:closed'), ('guard-broken:google-new-user-human-verified-passwordless', 'risk:boundary-broken')),
    'google-flush-user-before-link': ('W158A model95 boundary for a first-time Google user is flushed to allocate its id before the OAuth link row is written: the anchored production guard preserves the modeled boundary', ('guard:google-flush-user-before-link', 'boundary:closed'), ('guard-broken:google-flush-user-before-link', 'risk:boundary-broken')),
    'google-concurrent-winner-exact-subject': ('W158A model95 boundary for after a concurrent creation conflict the winner path re-queries the exact Google subject rather than trusting local state: the anchored production guard preserves the modeled boundary', ('guard:google-concurrent-winner-exact-subject', 'boundary:closed'), ('guard-broken:google-concurrent-winner-exact-subject', 'risk:boundary-broken')),
    'google-success-releases-reservation': ('W158A model95 boundary for a successful linked Google login commits first then releases the rate-limit reservation before returning the auth response: the anchored production guard preserves the modeled boundary', ('guard:google-success-releases-reservation', 'boundary:closed'), ('guard-broken:google-success-releases-reservation', 'risk:boundary-broken')),
    'agent-register-schema-list-caps': ('W158A model95 boundary for agent registration accepts at most thirty-two capability strings and thirty-two skill objects: the anchored production guard preserves the modeled boundary', ('guard:agent-register-schema-list-caps', 'boundary:closed'), ('guard-broken:agent-register-schema-list-caps', 'risk:boundary-broken')),
    'agent-capability-entry-1-128': ('W158A model95 boundary for each agent capability entry must contain one through one hundred twenty-eight characters: the anchored production guard preserves the modeled boundary', ('guard:agent-capability-entry-1-128', 'boundary:closed'), ('guard-broken:agent-capability-entry-1-128', 'risk:boundary-broken')),
    'agent-skill-validator-delegates-service': ('W158A model95 boundary for the agent route delegates skill validation to the service predicate rather than relying on transport parsing alone: the anchored production guard preserves the modeled boundary', ('guard:agent-skill-validator-delegates-service', 'boundary:closed'), ('guard-broken:agent-skill-validator-delegates-service', 'risk:boundary-broken')),
    'agent-skill-json-finite-compact-1024': ('W158A model95 boundary for agent skill metadata must serialize as finite compact JSON whose UTF-8 form is at most one thousand twenty-four bytes: the anchored production guard preserves the modeled boundary', ('guard:agent-skill-json-finite-compact-1024', 'boundary:closed'), ('guard-broken:agent-skill-json-finite-compact-1024', 'risk:boundary-broken')),
    'agent-route-default-local-url': ('W158A model95 boundary for an omitted agent URL defaults exactly to the authenticated local marker for the validated name: the anchored production guard preserves the modeled boundary', ('guard:agent-route-default-local-url', 'boundary:closed'), ('guard-broken:agent-route-default-local-url', 'risk:boundary-broken')),
    'agent-route-preauthorized-once': ('W158A model95 boundary for the agent REST route performs locked identity authorization before passing the explicit preauthorized marker into registration: the anchored production guard preserves the modeled boundary', ('guard:agent-route-preauthorized-once', 'boundary:closed'), ('guard-broken:agent-route-preauthorized-once', 'risk:boundary-broken')),
    'registration-url-local-or-policy-safe-error': ('W158A model95 boundary for agent registration accepts only the exact local marker or a policy-validated URL and reflects no URL or exception detail on rejection: the anchored production guard preserves the modeled boundary', ('guard:registration-url-local-or-policy-safe-error', 'boundary:closed'), ('guard-broken:registration-url-local-or-policy-safe-error', 'risk:boundary-broken')),
    'skill-nonfinite-rejected-before-serialization': ('W158A model95 boundary for agent skill entries are rejected before serialization when any nested number is non-finite: the anchored production guard preserves the modeled boundary', ('guard:skill-nonfinite-rejected-before-serialization', 'boundary:closed'), ('guard-broken:skill-nonfinite-rejected-before-serialization', 'risk:boundary-broken')),
    'skill-unserializable-rejected-valueerror': ('W158A model95 boundary for unserializable or recursive agent skill entries collapse to a validation error before database insertion: the anchored production guard preserves the modeled boundary', ('guard:skill-unserializable-rejected-valueerror', 'boundary:closed'), ('guard-broken:skill-unserializable-rejected-valueerror', 'risk:boundary-broken')),
    'register-revalidates-skills-before-select': ('W158A model95 boundary for the agent service validates supplied skill metadata before querying or writing the registry row: the anchored production guard preserves the modeled boundary', ('guard:register-revalidates-skills-before-select', 'boundary:closed'), ('guard-broken:register-revalidates-skills-before-select', 'risk:boundary-broken')),
    'agent-authorize-postgres-rowlock-populate': ('W158A model95 boundary for agent registration authorization re-reads the exact user under a PostgreSQL row lock with fresh state: the anchored production guard preserves the modeled boundary', ('guard:agent-authorize-postgres-rowlock-populate', 'boundary:closed'), ('guard-broken:agent-authorize-postgres-rowlock-populate', 'risk:boundary-broken')),
    'agent-name-comparison-exact-and-unique': ('W158A model95 boundary for the claimed agent name must compare exactly to the authenticated username and resolve to one unambiguous account row: the anchored production guard preserves the modeled boundary', ('guard:agent-name-comparison-exact-and-unique', 'boundary:closed'), ('guard-broken:agent-name-comparison-exact-and-unique', 'risk:boundary-broken')),
    'discovered-card-nonobject-skills-empty': ('W158A model95 boundary for a probed agent card that is not an object or whose skills field is not a list stores no skills: the anchored production guard preserves the modeled boundary', ('guard:discovered-card-nonobject-skills-empty', 'boundary:closed'), ('guard-broken:discovered-card-nonobject-skills-empty', 'risk:boundary-broken')),
    'discovered-nonfinite-skills-empty': ('W158A model95 boundary for a probed agent card containing any non-finite nested skill number stores an empty skills list rather than failing the database write: the anchored production guard preserves the modeled boundary', ('guard:discovered-nonfinite-skills-empty', 'boundary:closed'), ('guard-broken:discovered-nonfinite-skills-empty', 'risk:boundary-broken')),
    'discovery-probe-paths-order': ('W158A model95 boundary for agent discovery probes the well-known card path first and the A2A-prefixed fallback second: the anchored production guard preserves the modeled boundary', ('guard:discovery-probe-paths-order', 'boundary:closed'), ('guard-broken:discovery-probe-paths-order', 'risk:boundary-broken')),
    'discovery-upsert-exact-name-url': ('W158A model95 boundary for agent discovery updates only the registry row whose name and card URL both match exactly: the anchored production guard preserves the modeled boundary', ('guard:discovery-upsert-exact-name-url', 'boundary:closed'), ('guard-broken:discovery-upsert-exact-name-url', 'risk:boundary-broken')),
    'discovery-old-name-urls-deactivated': ('W158A model95 boundary for registering a new URL for a discovered agent deactivates older active rows for the same exact name: the anchored production guard preserves the modeled boundary', ('guard:discovery-old-name-urls-deactivated', 'boundary:closed'), ('guard-broken:discovery-old-name-urls-deactivated', 'risk:boundary-broken')),
    'room-storage-id-shape': ('W158A model95 boundary for room storage path identifiers use the exact bounded ASCII alphanumeric dot underscore hyphen shape: the anchored production guard preserves the modeled boundary', ('guard:room-storage-id-shape', 'boundary:closed'), ('guard-broken:room-storage-id-shape', 'risk:boundary-broken')),
    'hub-access-role-before-transport': ('W158A model95 boundary for file list and download authorization evaluates room role before the encrypted-transport gate using the merged access row: the anchored production guard preserves the modeled boundary', ('guard:hub-access-role-before-transport', 'boundary:closed'), ('guard-broken:hub-access-role-before-transport', 'risk:boundary-broken')),
    'list-files-page-limit-plus-one-hasmore': ('W158A model95 boundary for file listing uses bounded pagination fetches limit plus one and exposes has_more without returning the extra row: the anchored production guard preserves the modeled boundary', ('guard:list-files-page-limit-plus-one-hasmore', 'boundary:closed'), ('guard-broken:list-files-page-limit-plus-one-hasmore', 'risk:boundary-broken')),
    'upload-member-role-before-transport': ('W158A model95 boundary for file upload requires member permission before applying the encrypted-room transport rejection: the anchored production guard preserves the modeled boundary', ('guard:upload-member-role-before-transport', 'boundary:closed'), ('guard-broken:upload-member-role-before-transport', 'risk:boundary-broken')),
    'filename-sanitized-and-bounded': ('W158A model95 boundary for upload filenames are restricted to the safe alphabet and must be nonempty non-hidden and at most one hundred twenty-eight UTF-8 bytes: the anchored production guard preserves the modeled boundary', ('guard:filename-sanitized-and-bounded', 'boundary:closed'), ('guard-broken:filename-sanitized-and-bounded', 'risk:boundary-broken')),
    'upload-temp-write-bounded-recheck': ('W158A model95 boundary for file bytes are written to the bounded temporary object before membership and transport are rechecked: the anchored production guard preserves the modeled boundary', ('guard:upload-temp-write-bounded-recheck', 'boundary:closed'), ('guard-broken:upload-temp-write-bounded-recheck', 'risk:boundary-broken')),
    'upload-commit-failure-unlinks-temp': ('W158A model95 boundary for a database failure while creating the file row rolls back and deletes the temporary upload object: the anchored production guard preserves the modeled boundary', ('guard:upload-commit-failure-unlinks-temp', 'boundary:closed'), ('guard-broken:upload-commit-failure-unlinks-temp', 'risk:boundary-broken')),
    'download-room-pin-and-symlink-canonical': ('W158A model95 boundary for file download pins the row to the requested room and serves only a canonical non-symlink file directly inside the room directory: the anchored production guard preserves the modeled boundary', ('guard:download-room-pin-and-symlink-canonical', 'boundary:closed'), ('guard-broken:download-room-pin-and-symlink-canonical', 'risk:boundary-broken')),
    'room-access-single-outerjoin-user-scoped': ('W158A model95 boundary for the merged permission boundary loads the requested room and exactly the current user permission in one outer join: the anchored production guard preserves the modeled boundary', ('guard:room-access-single-outerjoin-user-scoped', 'boundary:closed'), ('guard-broken:room-access-single-outerjoin-user-scoped', 'risk:boundary-broken')),
    'permission-role-hierarchy-and-transient-room': ('W158A model95 boundary for permission enforcement uses the exact viewer member owner hierarchy denies inactive or unknown rows and keeps the already loaded room transiently attached: the anchored production guard preserves the modeled boundary', ('guard:permission-role-hierarchy-and-transient-room', 'boundary:closed'), ('guard-broken:permission-role-hierarchy-and-transient-room', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model95-auth-agent-files[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 158A model95 backend auth agent files boundary',
    )
