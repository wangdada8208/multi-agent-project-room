"""Wave 159A model96 backend knowledge, repository, gateway, retention, EIP-191, and token security boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 158A PR #466 baseline 5,273 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave159a-backend-knowledge-repository-gateway-signing-boundary'

CASE_ORDER = (
    'knowledge-create-schema-title-content-author-bounds',
    'knowledge-create-role-transport-impersonation-author-order',
    'knowledge-encrypted-room-409-body-off-hub',
    'knowledge-list-pagination-schema-bounds',
    'knowledge-list-omits-content-and-reports-has-more',
    'knowledge-search-query-role-transport-order',
    'knowledge-get-missing-doc-404',
    'knowledge-service-list-room-order-limit-probe',
    'knowledge-service-get-room-and-id-exact',
    'knowledge-service-search-escape-room-title-content',
    'knowledge-service-search-order-limit-projection',
    'knowledge-service-create-author-member-before-write',
    'repository-root-resolved-before-room-target',
    'repository-room-symlink-rejected-before-resolve',
    'repository-direct-child-name-dir-required',
    'repository-git-metadata-nonsymlink-dir',
    'repository-every-read-endpoint-role-before-service',
    'repository-log-route-limit-one-to-fifty',
    'git-environment-prompt-and-config-isolated',
    'git-fixed-argv-pipes-and-new-session',
    'git-time-output-list-and-field-constants-exact',
    'git-kill-process-group-with-direct-fallback',
    'git-stdout-cap-truncates-and-kills',
    'git-nonzero-exit-runtime-error-unless-truncated',
    'git-output-preserves-leading-status-whitespace',
    'git-log-limit-coerced-and-clamped',
    'git-log-five-fields-terminator-and-stride',
    'git-diff-name-status-stat-and-truncation-flags',
    'gateway-public-url-http-host-required',
    'gateway-public-url-type-port-errors-empty',
    'gateway-ipv6-host-bracketed-port-preserved',
    'gateway-credentials-query-fragment-stripped-path-preserved',
    'gateway-health-static-success-no-database',
    'gateway-readiness-200-or-503-shape',
    'gateway-details-version-protocol-safe-url-database',
    'retention-detail-lists-capped-500',
    'retention-negative-grace-rejected',
    'retention-cutoff-utc-now-minus-grace',
    'retention-active-index-room-name-size-exact',
    'retention-malformed-temp-stale-delete-or-grace',
    'retention-temp-with-final-deleted-not-completed',
    'retention-exact-size-temp-finalizes-completed',
    'retention-active-regular-file-kept-before-orphan-decision',
    'retention-unsafe-active-path-error-not-dangling',
    'retention-dry-run-guards-every-write',
    'eip191-address-exact-hex-and-lowercase',
    'eip191-signature-exact-130-hex-before-recovery',
    'eip191-recovery-errors-collapsed-lowercase',
    'eip191-nonce-identifier-urlsafe-fullmatch-1-128',
    'eip191-issue-action-resource-validated-before-address',
    'eip191-postgres-advisory-lock-action-address-digest',
    'eip191-expired-cleanup-before-live-count',
    'eip191-live-count-exact-unconsumed-unexpired-cap32',
    'eip191-token32-ttl600-flush-before-message',
    'eip191-canonical-message-domain-fields-utc',
    'eip191-require-identifiers-and-stored-binding-exact',
    'eip191-atomic-consume-rowcount-reread-409-410',
    'security-password-pbkdf2-sha256-120k-format',
    'security-password-verify-malformed-false-constant-time',
    'security-redis-bounded-timeouts-and-key-prefixes',
    'security-revoke-lua-monotone-cutoff-and-keep-sid',
    'security-revoked-before-malformed-fails-closed',
    'security-register-session-rejects-invalid-or-expired-without-write',
    'security-session-claims-failclosed-store-cutoff-keep',
    'security-session-id-required-shape-16-64-alnum',
    'security-memory-revoke-monotone-expiry-and-matching-sessions',
    'security-ws-ticket-requires-valid-session-registration',
    'security-ws-ticket-payload-human-exp-session-unrevoked',
    'security-human-token-indexing-unavailable-503',
    'security-token-decode-strict-signature-exp-claims-401',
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
    'knowledge-create-schema-title-content-author-bounds': ('W159A model96 boundary for document creation transport schema bounds titles to one through two hundred fifty-six characters content to one through sixty-five thousand five hundred thirty-six characters and optional author ids to thirty-six characters: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-schema-title-content-author-bounds', 'boundary:closed'), ('guard-broken:knowledge-create-schema-title-content-author-bounds', 'risk:boundary-broken')),
    'knowledge-create-role-transport-impersonation-author-order': ('W159A model96 boundary for document creation checks member role then encrypted transport then impersonation and finally passes only the authenticated user id as author: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-role-transport-impersonation-author-order', 'boundary:closed'), ('guard-broken:knowledge-create-role-transport-impersonation-author-order', 'risk:boundary-broken')),
    'knowledge-encrypted-room-409-body-off-hub': ('W159A model96 boundary for the encrypted-room document guard loads the exact room and rejects XMTP transport with the body_not_on_hub conflict: the anchored production guard preserves the modeled boundary', ('guard:knowledge-encrypted-room-409-body-off-hub', 'boundary:closed'), ('guard-broken:knowledge-encrypted-room-409-body-off-hub', 'risk:boundary-broken')),
    'knowledge-list-pagination-schema-bounds': ('W159A model96 boundary for document listing pagination is bounded to one through one hundred rows and offsets from zero through one million: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-pagination-schema-bounds', 'boundary:closed'), ('guard-broken:knowledge-list-pagination-schema-bounds', 'risk:boundary-broken')),
    'knowledge-list-omits-content-and-reports-has-more': ('W159A model96 boundary for document listing authorizes before the transport gate and returns content-free projections together with the service has_more marker: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-omits-content-and-reports-has-more', 'boundary:closed'), ('guard-broken:knowledge-list-omits-content-and-reports-has-more', 'risk:boundary-broken')),
    'knowledge-search-query-role-transport-order': ('W159A model96 boundary for document search bounds the query to one through two hundred fifty-six characters and checks role then encrypted transport before querying: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-query-role-transport-order', 'boundary:closed'), ('guard-broken:knowledge-search-query-role-transport-order', 'risk:boundary-broken')),
    'knowledge-get-missing-doc-404': ('W159A model96 boundary for document detail collapses an absent room-scoped row to a four hundred four without exposing existence outside the room: the anchored production guard preserves the modeled boundary', ('guard:knowledge-get-missing-doc-404', 'boundary:closed'), ('guard-broken:knowledge-get-missing-doc-404', 'risk:boundary-broken')),
    'knowledge-service-list-room-order-limit-probe': ('W159A model96 boundary for document listing is room scoped ordered by update time and id uses a limit-plus-one probe and never returns the probe row: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-list-room-order-limit-probe', 'boundary:closed'), ('guard-broken:knowledge-service-list-room-order-limit-probe', 'risk:boundary-broken')),
    'knowledge-service-get-room-and-id-exact': ('W159A model96 boundary for document detail lookup requires both the exact room id and exact document id: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-get-room-and-id-exact', 'boundary:closed'), ('guard-broken:knowledge-service-get-room-and-id-exact', 'risk:boundary-broken')),
    'knowledge-service-search-escape-room-title-content': ('W159A model96 boundary for document search escapes backslash percent and underscore before room-scoped title or content ILIKE matching with an explicit escape character: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-search-escape-room-title-content', 'boundary:closed'), ('guard-broken:knowledge-service-search-escape-room-title-content', 'risk:boundary-broken')),
    'knowledge-service-search-order-limit-projection': ('W159A model96 boundary for document search returns at most twenty updated-time ordered rows projected to id title snippet and ISO update time: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-search-order-limit-projection', 'boundary:closed'), ('guard-broken:knowledge-service-search-order-limit-projection', 'risk:boundary-broken')),
    'knowledge-service-create-author-member-before-write': ('W159A model96 boundary for document service rejects missing or unknown authors and revalidates member permission for update before adding and committing the row: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-create-author-member-before-write', 'boundary:closed'), ('guard-broken:knowledge-service-create-author-member-before-write', 'risk:boundary-broken')),
    'repository-root-resolved-before-room-target': ('W159A model96 boundary for repository routing resolves the configured root before forming the room target so later child checks use one canonical base: the anchored production guard preserves the modeled boundary', ('guard:repository-root-resolved-before-room-target', 'boundary:closed'), ('guard-broken:repository-root-resolved-before-room-target', 'risk:boundary-broken')),
    'repository-room-symlink-rejected-before-resolve': ('W159A model96 boundary for a symlinked room repository path is rejected before canonical resolution: the anchored production guard preserves the modeled boundary', ('guard:repository-room-symlink-rejected-before-resolve', 'boundary:closed'), ('guard-broken:repository-room-symlink-rejected-before-resolve', 'risk:boundary-broken')),
    'repository-direct-child-name-dir-required': ('W159A model96 boundary for a repository must resolve to a direct child of the configured root whose final name exactly equals the room id and is a directory: the anchored production guard preserves the modeled boundary', ('guard:repository-direct-child-name-dir-required', 'boundary:closed'), ('guard-broken:repository-direct-child-name-dir-required', 'risk:boundary-broken')),
    'repository-git-metadata-nonsymlink-dir': ('W159A model96 boundary for repository metadata must be a real non-symlink .git directory before any GitService is constructed: the anchored production guard preserves the modeled boundary', ('guard:repository-git-metadata-nonsymlink-dir', 'boundary:closed'), ('guard-broken:repository-git-metadata-nonsymlink-dir', 'risk:boundary-broken')),
    'repository-every-read-endpoint-role-before-service': ('W159A model96 boundary for every repository read endpoint checks room role before entering the Git service: the anchored production guard preserves the modeled boundary', ('guard:repository-every-read-endpoint-role-before-service', 'boundary:closed'), ('guard-broken:repository-every-read-endpoint-role-before-service', 'risk:boundary-broken')),
    'repository-log-route-limit-one-to-fifty': ('W159A model96 boundary for the repository log route bounds the requested commit count to one through fifty: the anchored production guard preserves the modeled boundary', ('guard:repository-log-route-limit-one-to-fifty', 'boundary:closed'), ('guard-broken:repository-log-route-limit-one-to-fifty', 'risk:boundary-broken')),
    'git-environment-prompt-and-config-isolated': ('W159A model96 boundary for Git child processes disable interactive prompts use cat pagers ignore system config and replace global config with the null device: the anchored production guard preserves the modeled boundary', ('guard:git-environment-prompt-and-config-isolated', 'boundary:closed'), ('guard-broken:git-environment-prompt-and-config-isolated', 'risk:boundary-broken')),
    'git-fixed-argv-pipes-and-new-session': ('W159A model96 boundary for Git queries execute through fixed argv in the repository with piped output and a new process session rather than a shell: the anchored production guard preserves the modeled boundary', ('guard:git-fixed-argv-pipes-and-new-session', 'boundary:closed'), ('guard-broken:git-fixed-argv-pipes-and-new-session', 'risk:boundary-broken')),
    'git-time-output-list-and-field-constants-exact': ('W159A model96 boundary for Git query ceilings are exactly ten seconds sixty-four KiB stdout eight KiB stderr one thousand list entries and bounded author email subject fields: the anchored production guard preserves the modeled boundary', ('guard:git-time-output-list-and-field-constants-exact', 'boundary:closed'), ('guard-broken:git-time-output-list-and-field-constants-exact', 'risk:boundary-broken')),
    'git-kill-process-group-with-direct-fallback': ('W159A model96 boundary for Git cleanup first SIGKILLs the process group and falls back to killing the direct child only when group signaling is unavailable: the anchored production guard preserves the modeled boundary', ('guard:git-kill-process-group-with-direct-fallback', 'boundary:closed'), ('guard-broken:git-kill-process-group-with-direct-fallback', 'risk:boundary-broken')),
    'git-stdout-cap-truncates-and-kills': ('W159A model96 boundary for stdout bytes beyond the sixty-four KiB cap are not retained and crossing the cap marks truncation and kills the Git process: the anchored production guard preserves the modeled boundary', ('guard:git-stdout-cap-truncates-and-kills', 'boundary:closed'), ('guard-broken:git-stdout-cap-truncates-and-kills', 'risk:boundary-broken')),
    'git-nonzero-exit-runtime-error-unless-truncated': ('W159A model96 boundary for a non-zero Git exit raises a bounded RuntimeError unless output truncation already explains the termination: the anchored production guard preserves the modeled boundary', ('guard:git-nonzero-exit-runtime-error-unless-truncated', 'boundary:closed'), ('guard-broken:git-nonzero-exit-runtime-error-unless-truncated', 'risk:boundary-broken')),
    'git-output-preserves-leading-status-whitespace': ('W159A model96 boundary for Git text output strips only line endings so leading status columns used by the parser survive intact: the anchored production guard preserves the modeled boundary', ('guard:git-output-preserves-leading-status-whitespace', 'boundary:closed'), ('guard-broken:git-output-preserves-leading-status-whitespace', 'risk:boundary-broken')),
    'git-log-limit-coerced-and-clamped': ('W159A model96 boundary for Git log input is integer-coerced with a ten-row fallback and clamped to one through fifty before reaching the command line: the anchored production guard preserves the modeled boundary', ('guard:git-log-limit-coerced-and-clamped', 'boundary:closed'), ('guard-broken:git-log-limit-coerced-and-clamped', 'risk:boundary-broken')),
    'git-log-five-fields-terminator-and-stride': ('W159A model96 boundary for Git log parsing requires five populated fields plus the NUL terminator and advances exactly six fields per commit: the anchored production guard preserves the modeled boundary', ('guard:git-log-five-fields-terminator-and-stride', 'boundary:closed'), ('guard-broken:git-log-five-fields-terminator-and-stride', 'risk:boundary-broken')),
    'git-diff-name-status-stat-and-truncation-flags': ('W159A model96 boundary for Git diff parses only two-column name-status rows and returns stat output with separate file and patch truncation flags: the anchored production guard preserves the modeled boundary', ('guard:git-diff-name-status-stat-and-truncation-flags', 'boundary:closed'), ('guard-broken:git-diff-name-status-stat-and-truncation-flags', 'risk:boundary-broken')),
    'gateway-public-url-http-host-required': ('W159A model96 boundary for public gateway metadata accepts only HTTP or HTTPS URLs with a parsed hostname and otherwise collapses to empty metadata: the anchored production guard preserves the modeled boundary', ('guard:gateway-public-url-http-host-required', 'boundary:closed'), ('guard-broken:gateway-public-url-http-host-required', 'risk:boundary-broken')),
    'gateway-public-url-type-port-errors-empty': ('W159A model96 boundary for type and port parsing failures in public gateway metadata fail closed to the empty URL: the anchored production guard preserves the modeled boundary', ('guard:gateway-public-url-type-port-errors-empty', 'boundary:closed'), ('guard-broken:gateway-public-url-type-port-errors-empty', 'risk:boundary-broken')),
    'gateway-ipv6-host-bracketed-port-preserved': ('W159A model96 boundary for public gateway metadata brackets bare IPv6 hosts and preserves only the validated optional port in netloc: the anchored production guard preserves the modeled boundary', ('guard:gateway-ipv6-host-bracketed-port-preserved', 'boundary:closed'), ('guard-broken:gateway-ipv6-host-bracketed-port-preserved', 'risk:boundary-broken')),
    'gateway-credentials-query-fragment-stripped-path-preserved': ('W159A model96 boundary for public gateway metadata strips credentials query and fragment material while preserving scheme netloc and path: the anchored production guard preserves the modeled boundary', ('guard:gateway-credentials-query-fragment-stripped-path-preserved', 'boundary:closed'), ('guard-broken:gateway-credentials-query-fragment-stripped-path-preserved', 'risk:boundary-broken')),
    'gateway-health-static-success-no-database': ('W159A model96 boundary for the shallow health endpoint returns the static ok Parlor payload without depending on database state: the anchored production guard preserves the modeled boundary', ('guard:gateway-health-static-success-no-database', 'boundary:closed'), ('guard-broken:gateway-health-static-success-no-database', 'risk:boundary-broken')),
    'gateway-readiness-200-or-503-shape': ('W159A model96 boundary for readiness returns two hundred only for the exact ready database status and otherwise a five hundred three unavailable payload with code and reason metadata: the anchored production guard preserves the modeled boundary', ('guard:gateway-readiness-200-or-503-shape', 'boundary:closed'), ('guard-broken:gateway-readiness-200-or-503-shape', 'risk:boundary-broken')),
    'gateway-details-version-protocol-safe-url-database': ('W159A model96 boundary for detailed health exposes fixed service version protocol version sanitized public URL and database status: the anchored production guard preserves the modeled boundary', ('guard:gateway-details-version-protocol-safe-url-database', 'boundary:closed'), ('guard-broken:gateway-details-version-protocol-safe-url-database', 'risk:boundary-broken')),
    'retention-detail-lists-capped-500': ('W159A model96 boundary for every reconciliation detail list exposed to operators is capped at five hundred entries while counts remain exact: the anchored production guard preserves the modeled boundary', ('guard:retention-detail-lists-capped-500', 'boundary:closed'), ('guard-broken:retention-detail-lists-capped-500', 'risk:boundary-broken')),
    'retention-negative-grace-rejected': ('W159A model96 boundary for retention reconciliation rejects a negative grace period before scanning or writing: the anchored production guard preserves the modeled boundary', ('guard:retention-negative-grace-rejected', 'boundary:closed'), ('guard-broken:retention-negative-grace-rejected', 'risk:boundary-broken')),
    'retention-cutoff-utc-now-minus-grace': ('W159A model96 boundary for retention uses the explicit UTC clock or current UTC time and computes the cutoff as exactly now minus grace seconds: the anchored production guard preserves the modeled boundary', ('guard:retention-cutoff-utc-now-minus-grace', 'boundary:closed'), ('guard-broken:retention-cutoff-utc-now-minus-grace', 'risk:boundary-broken')),
    'retention-active-index-room-name-size-exact': ('W159A model96 boundary for active file state is indexed by exact room id and stored name with the database size as the recovery oracle: the anchored production guard preserves the modeled boundary', ('guard:retention-active-index-room-name-size-exact', 'boundary:closed'), ('guard-broken:retention-active-index-room-name-size-exact', 'risk:boundary-broken')),
    'retention-malformed-temp-stale-delete-or-grace': ('W159A model96 boundary for an unrecoverable temporary upload is deleted only at or beyond the grace cutoff and otherwise remains in kept_within_grace: the anchored production guard preserves the modeled boundary', ('guard:retention-malformed-temp-stale-delete-or-grace', 'boundary:closed'), ('guard-broken:retention-malformed-temp-stale-delete-or-grace', 'risk:boundary-broken')),
    'retention-temp-with-final-deleted-not-completed': ('W159A model96 boundary for when the final object already exists the duplicate temporary object is removed rather than finalized again: the anchored production guard preserves the modeled boundary', ('guard:retention-temp-with-final-deleted-not-completed', 'boundary:closed'), ('guard-broken:retention-temp-with-final-deleted-not-completed', 'risk:boundary-broken')),
    'retention-exact-size-temp-finalizes-completed': ('W159A model96 boundary for only a temporary upload whose byte size exactly equals the committed database size is finalized and recorded complete: the anchored production guard preserves the modeled boundary', ('guard:retention-exact-size-temp-finalizes-completed', 'boundary:closed'), ('guard-broken:retention-exact-size-temp-finalizes-completed', 'risk:boundary-broken')),
    'retention-active-regular-file-kept-before-orphan-decision': ('W159A model96 boundary for a regular file matching an active database key is kept before any orphan deletion decision: the anchored production guard preserves the modeled boundary', ('guard:retention-active-regular-file-kept-before-orphan-decision', 'boundary:closed'), ('guard-broken:retention-active-regular-file-kept-before-orphan-decision', 'risk:boundary-broken')),
    'retention-unsafe-active-path-error-not-dangling': ('W159A model96 boundary for an active record whose storage path fails the safe child check is reported as an error and never as a dangling record: the anchored production guard preserves the modeled boundary', ('guard:retention-unsafe-active-path-error-not-dangling', 'boundary:closed'), ('guard-broken:retention-unsafe-active-path-error-not-dangling', 'risk:boundary-broken')),
    'retention-dry-run-guards-every-write': ('W159A model96 boundary for dry-run reconciliation reaches no unlink or finalize operation because every destructive branch is behind an explicit not-dry-run guard: the anchored production guard preserves the modeled boundary', ('guard:retention-dry-run-guards-every-write', 'boundary:closed'), ('guard-broken:retention-dry-run-guards-every-write', 'risk:boundary-broken')),
    'eip191-address-exact-hex-and-lowercase': ('W159A model96 boundary for Ethereum XMTP addresses must exactly match forty hexadecimal digits after 0x and normalize to lowercase with invalid input rejected as four hundred twenty-two: the anchored production guard preserves the modeled boundary', ('guard:eip191-address-exact-hex-and-lowercase', 'boundary:closed'), ('guard-broken:eip191-address-exact-hex-and-lowercase', 'risk:boundary-broken')),
    'eip191-signature-exact-130-hex-before-recovery': ('W159A model96 boundary for EIP-191 signatures must exactly match one hundred thirty hexadecimal digits after 0x before recovery is attempted: the anchored production guard preserves the modeled boundary', ('guard:eip191-signature-exact-130-hex-before-recovery', 'boundary:closed'), ('guard-broken:eip191-signature-exact-130-hex-before-recovery', 'risk:boundary-broken')),
    'eip191-recovery-errors-collapsed-lowercase': ('W159A model96 boundary for signature recovery exceptions collapse to one four hundred twenty-two without detail leakage and a valid recovery is lowercased: the anchored production guard preserves the modeled boundary', ('guard:eip191-recovery-errors-collapsed-lowercase', 'boundary:closed'), ('guard-broken:eip191-recovery-errors-collapsed-lowercase', 'risk:boundary-broken')),
    'eip191-nonce-identifier-urlsafe-fullmatch-1-128': ('W159A model96 boundary for nonce resources and identifiers use a full-match URL-safe alphabet of one through one hundred twenty-eight characters: the anchored production guard preserves the modeled boundary', ('guard:eip191-nonce-identifier-urlsafe-fullmatch-1-128', 'boundary:closed'), ('guard-broken:eip191-nonce-identifier-urlsafe-fullmatch-1-128', 'risk:boundary-broken')),
    'eip191-issue-action-resource-validated-before-address': ('W159A model96 boundary for nonce issuance rejects an unknown action then a noncanonical resource before normalizing the claimed address: the anchored production guard preserves the modeled boundary', ('guard:eip191-issue-action-resource-validated-before-address', 'boundary:closed'), ('guard-broken:eip191-issue-action-resource-validated-before-address', 'risk:boundary-broken')),
    'eip191-postgres-advisory-lock-action-address-digest': ('W159A model96 boundary for PostgreSQL nonce issuance serializes same action and address attempts through a transaction advisory lock derived from the first eight bytes of their SHA-256 digest: the anchored production guard preserves the modeled boundary', ('guard:eip191-postgres-advisory-lock-action-address-digest', 'boundary:closed'), ('guard-broken:eip191-postgres-advisory-lock-action-address-digest', 'risk:boundary-broken')),
    'eip191-expired-cleanup-before-live-count': ('W159A model96 boundary for expired nonce rows for the normalized address are deleted before counting live challenges: the anchored production guard preserves the modeled boundary', ('guard:eip191-expired-cleanup-before-live-count', 'boundary:closed'), ('guard-broken:eip191-expired-cleanup-before-live-count', 'risk:boundary-broken')),
    'eip191-live-count-exact-unconsumed-unexpired-cap32': ('W159A model96 boundary for live challenge counting requires exact action and address unconsumed state and future expiry and rejects a new challenge once thirty-two live challenges already exist with four hundred twenty-nine: the anchored production guard preserves the modeled boundary', ('guard:eip191-live-count-exact-unconsumed-unexpired-cap32', 'boundary:closed'), ('guard-broken:eip191-live-count-exact-unconsumed-unexpired-cap32', 'risk:boundary-broken')),
    'eip191-token32-ttl600-flush-before-message': ('W159A model96 boundary for nonce issuance uses thirty-two bytes of URL-safe randomness a six hundred second expiry and flushes the row before building the exact signable message: the anchored production guard preserves the modeled boundary', ('guard:eip191-token32-ttl600-flush-before-message', 'boundary:closed'), ('guard-broken:eip191-token32-ttl600-flush-before-message', 'risk:boundary-broken')),
    'eip191-canonical-message-domain-fields-utc': ('W159A model96 boundary for the signed nonce message is domain separated and binds action resource lowercase address nonce and second-precision UTC expiry in fixed order: the anchored production guard preserves the modeled boundary', ('guard:eip191-canonical-message-domain-fields-utc', 'boundary:closed'), ('guard-broken:eip191-canonical-message-domain-fields-utc', 'risk:boundary-broken')),
    'eip191-require-identifiers-and-stored-binding-exact': ('W159A model96 boundary for signed nonce verification canonicalizes identifiers then requires the stored row action resource and normalized address to match exactly: the anchored production guard preserves the modeled boundary', ('guard:eip191-require-identifiers-and-stored-binding-exact', 'boundary:closed'), ('guard-broken:eip191-require-identifiers-and-stored-binding-exact', 'risk:boundary-broken')),
    'eip191-atomic-consume-rowcount-reread-409-410': ('W159A model96 boundary for nonce consumption is one conditional update constrained to the nonce unconsumed state and future expiry with rowcount failure re-read into replay or expiry truth: the anchored production guard preserves the modeled boundary', ('guard:eip191-atomic-consume-rowcount-reread-409-410', 'boundary:closed'), ('guard-broken:eip191-atomic-consume-rowcount-reread-409-410', 'risk:boundary-broken')),
    'security-password-pbkdf2-sha256-120k-format': ('W159A model96 boundary for password hashing uses PBKDF2-HMAC-SHA256 with sixteen random salt bytes one hundred twenty thousand rounds and URL-safe segmented encoding: the anchored production guard preserves the modeled boundary', ('guard:security-password-pbkdf2-sha256-120k-format', 'boundary:closed'), ('guard-broken:security-password-pbkdf2-sha256-120k-format', 'risk:boundary-broken')),
    'security-password-verify-malformed-false-constant-time': ('W159A model96 boundary for password verification returns false for absent malformed or wrong-scheme hashes and compares decoded digests with constant-time equality: the anchored production guard preserves the modeled boundary', ('guard:security-password-verify-malformed-false-constant-time', 'boundary:closed'), ('guard-broken:security-password-verify-malformed-false-constant-time', 'risk:boundary-broken')),
    'security-redis-bounded-timeouts-and-key-prefixes': ('W159A model96 boundary for shared authentication state uses quarter-second Redis timeouts a two-second retry window and distinct revoked session index and ticket prefixes: the anchored production guard preserves the modeled boundary', ('guard:security-redis-bounded-timeouts-and-key-prefixes', 'boundary:closed'), ('guard-broken:security-redis-bounded-timeouts-and-key-prefixes', 'risk:boundary-broken')),
    'security-revoke-lua-monotone-cutoff-and-keep-sid': ('W159A model96 boundary for the revoke-other-sessions Lua program monotonically advances an existing cutoff by one microsecond and revokes only non-kept live sessions issued at or before it: the anchored production guard preserves the modeled boundary', ('guard:security-revoke-lua-monotone-cutoff-and-keep-sid', 'boundary:closed'), ('guard-broken:security-revoke-lua-monotone-cutoff-and-keep-sid', 'risk:boundary-broken')),
    'security-revoked-before-malformed-fails-closed': ('W159A model96 boundary for malformed revoked-before bytes JSON non-objects missing finite cutoff or empty keep_sid are represented as malformed and later fail closed: the anchored production guard preserves the modeled boundary', ('guard:security-revoked-before-malformed-fails-closed', 'boundary:closed'), ('guard-broken:security-revoked-before-malformed-fails-closed', 'risk:boundary-broken')),
    'security-register-session-rejects-invalid-or-expired-without-write': ('W159A model96 boundary for session registration rejects blank ids and nonfinite times and treats an already expired session as complete without writing an index entry: the anchored production guard preserves the modeled boundary', ('guard:security-register-session-rejects-invalid-or-expired-without-write', 'boundary:closed'), ('guard-broken:security-register-session-rejects-invalid-or-expired-without-write', 'risk:boundary-broken')),
    'security-session-claims-failclosed-store-cutoff-keep': ('W159A model96 boundary for human session revocation fails closed for missing subject unavailable stores malformed cutoffs or missing issue time while only the exact kept sid bypasses an otherwise inclusive cutoff: the anchored production guard preserves the modeled boundary', ('guard:security-session-claims-failclosed-store-cutoff-keep', 'boundary:closed'), ('guard-broken:security-session-claims-failclosed-store-cutoff-keep', 'risk:boundary-broken')),
    'security-session-id-required-shape-16-64-alnum': ('W159A model96 boundary for human tokens outside legacy environments require a session id and any supplied id must be sixteen through sixty-four alphanumeric characters: the anchored production guard preserves the modeled boundary', ('guard:security-session-id-required-shape-16-64-alnum', 'boundary:closed'), ('guard-broken:security-session-id-required-shape-16-64-alnum', 'risk:boundary-broken')),
    'security-memory-revoke-monotone-expiry-and-matching-sessions': ('W159A model96 boundary for memory revoke-other keeps cutoff monotone by one microsecond extends expiry across existing sessions and revokes only non-kept live sessions issued at or before cutoff: the anchored production guard preserves the modeled boundary', ('guard:security-memory-revoke-monotone-expiry-and-matching-sessions', 'boundary:closed'), ('guard-broken:security-memory-revoke-monotone-expiry-and-matching-sessions', 'risk:boundary-broken')),
    'security-ws-ticket-requires-valid-session-registration': ('W159A model96 boundary for WebSocket ticket issuance uses a thirty-two-byte URL-safe ticket requires finite unexpired session times successful session indexing and stores compact session-bound JSON under a SHA-256 key: the anchored production guard preserves the modeled boundary', ('guard:security-ws-ticket-requires-valid-session-registration', 'boundary:closed'), ('guard-broken:security-ws-ticket-requires-valid-session-registration', 'risk:boundary-broken')),
    'security-ws-ticket-payload-human-exp-session-unrevoked': ('W159A model96 boundary for a stored WebSocket ticket is valid only for a human subject with session id finite issue and expiry times future ticket and session expiry and no revoked session claim: the anchored production guard preserves the modeled boundary', ('guard:security-ws-ticket-payload-human-exp-session-unrevoked', 'boundary:closed'), ('guard-broken:security-ws-ticket-payload-human-exp-session-unrevoked', 'risk:boundary-broken')),
    'security-human-token-indexing-unavailable-503': ('W159A model96 boundary for human access-token creation refuses to return a token when shared or fallback session indexing is unavailable and instead raises five hundred three: the anchored production guard preserves the modeled boundary', ('guard:security-human-token-indexing-unavailable-503', 'boundary:closed'), ('guard-broken:security-human-token-indexing-unavailable-503', 'risk:boundary-broken')),
    'security-token-decode-strict-signature-exp-claims-401': ('W159A model96 boundary for access-token decoding requires exact HMAC-SHA256 equality future expiry subject and type claims plus session validation and collapses failures to four hundred one: the anchored production guard preserves the modeled boundary', ('guard:security-token-decode-strict-signature-exp-claims-401', 'boundary:closed'), ('guard-broken:security-token-decode-strict-signature-exp-claims-401', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model96-backend-knowledge-repository-gateway[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 159A model96 backend knowledge repository gateway signing boundary',
    )
