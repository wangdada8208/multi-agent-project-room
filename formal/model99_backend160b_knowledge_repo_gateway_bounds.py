"""Wave 162A model99 backend Wave 160B knowledge, repository, gateway, file, database, pairing, seat, and revocation boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 161A baseline 5,691 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave162a-backend160b-knowledge-repo-gateway-boundary'

CASE_ORDER = (
    'knowledge-create-schema-length-bounds',
    'knowledge-title-validator-metadata-no-newline',
    'knowledge-content-validator-metadata-allow-newline',
    'knowledge-encrypted-helper-room-transport-409',
    'knowledge-search-reject-blank-unclean-422',
    'knowledge-pagination-canonical-limit-offset-422',
    'knowledge-create-order-member-transport-impersonation-author',
    'knowledge-list-canonical-role-transport-before-service-shape',
    'knowledge-search-role-transport-clean-before-service',
    'knowledge-get-role-transport-before-read-404-full',
    'repository-root-resolved-before-target',
    'repository-room-symlink-before-resolve',
    'repository-direct-child-name-dir-required',
    'repository-git-metadata-nonsymlink-dir',
    'repository-status-role-before-threaded-service-error',
    'repository-branch-role-before-threaded-service-error',
    'repository-log-limit-role-commits-shape-error',
    'repository-diff-role-before-threaded-service-error',
    'gateway-url-strip-scheme-host-required',
    'gateway-url-type-value-port-errors-empty',
    'gateway-ipv6-host-bracketed-port-preserved',
    'gateway-credentials-query-fragment-stripped-path-preserved',
    'gateway-health-static-ok-no-database',
    'gateway-ready-200-shape-revision',
    'gateway-notready-503-safe-code-reason',
    'gateway-details-version-protocol-safeurl-database',
    'files-room-storage-id-shape-before-path',
    'files-access-single-query-role-before-transport',
    'files-recheck-member-transport-unlinks-on-error',
    'files-list-scoped-order-offset-lookahead-shape',
    'files-upload-auth-transport-safepath-before-multipart',
    'files-upload-firstchunk-filename-empty-order',
    'files-filename-charset-dot-utf8-128-before-write',
    'files-stored-path-containment-before-temp-write',
    'files-write-cap-413-recheck-after-temp',
    'files-record-commit-rollback-refresh-finalize-order',
    'files-download-record-room-before-filesystem',
    'files-download-strict-symlink-parent-regular-fileresponse',
    'database-engine-pool-bounded-session-noexpire',
    'database-init-imports-models-before-create',
    'database-createall-only-dev-test-sqlite-lease-sqlite',
    'database-production-connect-select1-no-createall',
    'database-getdb-finally-closes-session',
    'database-health-select1-connected-generic-error',
    'database-readiness-timeout-revision-critical-users',
    'database-readiness-rollback-devfallback-scrub-stable-codes',
    'pairing-issue-ratelimit-human-rowlock-before-count',
    'pairing-active-count-cap-rollback-before-insert',
    'pairing-row-hash-salt-commit-install-quoted',
    'pairing-list-stable-order-safe-projection',
    'pairing-local-session-device-seat-role-reread-hmac',
    'pairing-join-lock-helper-owner-member-mint-commit',
    'pairing-consume-conditional-rowcount-rollback-device-commit',
    'pairing-auth-token-revoked-owner-lastseen-minute',
    'seats-owner-resolution-helper-before-agent',
    'seats-manage-roomlock-permission-owner-or-own-member',
    'seats-mark-roompin-manage-conditional-idempotent-commit',
    'seats-pause-manage-fresh-removed-transition-commit',
    'seats-agent-status-own-removed-visible-exact',
    'seats-refresh-cloud-lock-recheck-membership-sponsor-token',
    'seats-create-ticket-lock-bind-agentkey-rowlock-digest',
    'seats-create-roomlock-owner-room-permission-before-consume',
    'seats-ticket-consume-rowcount-replay-exact-active',
    'seats-membership-nested-seat-nested-integrity-retry',
    'seats-removed-revocation-blocks-reseat-reset-commit-grant',
    'seats-heartbeat-since-union-cursor-revoked-suppressed-diffcase',
    'revocation-active-target-revoking-newest-generation-limit',
    'revocation-seat-roomuser-exact-active-keys',
    'revocation-member-exists-exact-latest-created-generation',
    'revocation-generation-maxplusone-nested-conflict-active409',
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
    'knowledge-create-schema-length-bounds': ('W162A model99 boundary for knowledge creation schema bounds title at one-to-two-hundred-fifty-six characters content at one-to-sixty-five-thousand-five-hundred-thirty-six characters and optional author id at thirty-six characters: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-schema-length-bounds', 'boundary:closed'), ('guard-broken:knowledge-create-schema-length-bounds', 'risk:boundary-broken')),
    'knowledge-title-validator-metadata-no-newline': ('W162A model99 boundary for knowledge document titles use the strict metadata unicode boundary without the newline allowance: the anchored production guard preserves the modeled boundary', ('guard:knowledge-title-validator-metadata-no-newline', 'boundary:closed'), ('guard-broken:knowledge-title-validator-metadata-no-newline', 'risk:boundary-broken')),
    'knowledge-content-validator-metadata-allow-newline': ('W162A model99 boundary for knowledge document content uses the metadata unicode boundary with newline-bearing markdown explicitly allowed: the anchored production guard preserves the modeled boundary', ('guard:knowledge-content-validator-metadata-allow-newline', 'boundary:closed'), ('guard-broken:knowledge-content-validator-metadata-allow-newline', 'risk:boundary-broken')),
    'knowledge-encrypted-helper-room-transport-409': ('W162A model99 boundary for the knowledge encrypted-room gate loads the exact room and raises 409 body-not-on-hub only when its transport is xmtp: the anchored production guard preserves the modeled boundary', ('guard:knowledge-encrypted-helper-room-transport-409', 'boundary:closed'), ('guard-broken:knowledge-encrypted-helper-room-transport-409', 'risk:boundary-broken')),
    'knowledge-search-reject-blank-unclean-422': ('W162A model99 boundary for knowledge search rejects whitespace-only or metadata-unclean query text with 422 before it can reach the service: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-reject-blank-unclean-422', 'boundary:closed'), ('guard-broken:knowledge-search-reject-blank-unclean-422', 'risk:boundary-broken')),
    'knowledge-pagination-canonical-limit-offset-422': ('W162A model99 boundary for knowledge document listing requires canonical limit and offset query values together and rejects any noncanonical duplicate or lossy value with 422: the anchored production guard preserves the modeled boundary', ('guard:knowledge-pagination-canonical-limit-offset-422', 'boundary:closed'), ('guard-broken:knowledge-pagination-canonical-limit-offset-422', 'risk:boundary-broken')),
    'knowledge-create-order-member-transport-impersonation-author': ('W162A model99 boundary for knowledge creation enforces member role then encrypted-room exclusion then author impersonation rejection and always writes the current user as author: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-order-member-transport-impersonation-author', 'boundary:closed'), ('guard-broken:knowledge-create-order-member-transport-impersonation-author', 'risk:boundary-broken')),
    'knowledge-list-canonical-role-transport-before-service-shape': ('W162A model99 boundary for knowledge listing validates canonical pagination before role and transport checks and its response omits document content while echoing limit offset and has-more: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-canonical-role-transport-before-service-shape', 'boundary:closed'), ('guard-broken:knowledge-list-canonical-role-transport-before-service-shape', 'risk:boundary-broken')),
    'knowledge-search-role-transport-clean-before-service': ('W162A model99 boundary for knowledge search authorizes the caller and applies the encrypted-room gate before validating the plaintext query and calling the search service: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-role-transport-clean-before-service', 'boundary:closed'), ('guard-broken:knowledge-search-role-transport-clean-before-service', 'risk:boundary-broken')),
    'knowledge-get-role-transport-before-read-404-full': ('W162A model99 boundary for knowledge document retrieval authorizes role and transport before reading by room and id and returns 404 for a missing document before exposing full content: the anchored production guard preserves the modeled boundary', ('guard:knowledge-get-role-transport-before-read-404-full', 'boundary:closed'), ('guard-broken:knowledge-get-role-transport-before-read-404-full', 'risk:boundary-broken')),
    'repository-root-resolved-before-target': ('W162A model99 boundary for repository resolution resolves the configured root before constructing the raw room target inside that root: the anchored production guard preserves the modeled boundary', ('guard:repository-root-resolved-before-target', 'boundary:closed'), ('guard-broken:repository-root-resolved-before-target', 'risk:boundary-broken')),
    'repository-room-symlink-before-resolve': ('W162A model99 boundary for a symlink at the raw repository room path is rejected before resolution can follow it outside the configured root: the anchored production guard preserves the modeled boundary', ('guard:repository-room-symlink-before-resolve', 'boundary:closed'), ('guard-broken:repository-room-symlink-before-resolve', 'risk:boundary-broken')),
    'repository-direct-child-name-dir-required': ('W162A model99 boundary for the resolved repository must remain a direct child of the configured root keep the exact room id as its name and be a directory: the anchored production guard preserves the modeled boundary', ('guard:repository-direct-child-name-dir-required', 'boundary:closed'), ('guard-broken:repository-direct-child-name-dir-required', 'risk:boundary-broken')),
    'repository-git-metadata-nonsymlink-dir': ('W162A model99 boundary for the repository metadata path must be a real nonsymlink dot-git directory before a git service can be constructed: the anchored production guard preserves the modeled boundary', ('guard:repository-git-metadata-nonsymlink-dir', 'boundary:closed'), ('guard-broken:repository-git-metadata-nonsymlink-dir', 'risk:boundary-broken')),
    'repository-status-role-before-threaded-service-error': ('W162A model99 boundary for git status enforces room role before constructing the service in a worker thread and maps service runtime failure to a 500 without exposing internals: the anchored production guard preserves the modeled boundary', ('guard:repository-status-role-before-threaded-service-error', 'boundary:closed'), ('guard-broken:repository-status-role-before-threaded-service-error', 'risk:boundary-broken')),
    'repository-branch-role-before-threaded-service-error': ('W162A model99 boundary for git branch enforces room role before constructing the service in a worker thread and maps service runtime failure to a 500 without exposing internals: the anchored production guard preserves the modeled boundary', ('guard:repository-branch-role-before-threaded-service-error', 'boundary:closed'), ('guard-broken:repository-branch-role-before-threaded-service-error', 'risk:boundary-broken')),
    'repository-log-limit-role-commits-shape-error': ('W162A model99 boundary for git log accepts only the schema-bounded one-to-fifty limit enforces role before the threaded service and returns only a commits envelope or the fixed 500: the anchored production guard preserves the modeled boundary', ('guard:repository-log-limit-role-commits-shape-error', 'boundary:closed'), ('guard-broken:repository-log-limit-role-commits-shape-error', 'risk:boundary-broken')),
    'repository-diff-role-before-threaded-service-error': ('W162A model99 boundary for git diff enforces room role before constructing the service in a worker thread and maps service runtime failure to a 500 without exposing internals: the anchored production guard preserves the modeled boundary', ('guard:repository-diff-role-before-threaded-service-error', 'boundary:closed'), ('guard-broken:repository-diff-role-before-threaded-service-error', 'risk:boundary-broken')),
    'gateway-url-strip-scheme-host-required': ('W162A model99 boundary for the public gateway url parser trims input lowercases scheme and accepts only http or https with a parsed hostname: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-strip-scheme-host-required', 'boundary:closed'), ('guard-broken:gateway-url-strip-scheme-host-required', 'risk:boundary-broken')),
    'gateway-url-type-value-port-errors-empty': ('W162A model99 boundary for public url sanitization fails closed to an empty string for type value or invalid-port errors: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-type-value-port-errors-empty', 'boundary:closed'), ('guard-broken:gateway-url-type-value-port-errors-empty', 'risk:boundary-broken')),
    'gateway-ipv6-host-bracketed-port-preserved': ('W162A model99 boundary for an ipv6 public host is bracketed before reconstruction and a valid parsed port is preserved in network location form: the anchored production guard preserves the modeled boundary', ('guard:gateway-ipv6-host-bracketed-port-preserved', 'boundary:closed'), ('guard-broken:gateway-ipv6-host-bracketed-port-preserved', 'risk:boundary-broken')),
    'gateway-credentials-query-fragment-stripped-path-preserved': ('W162A model99 boundary for the safe public url drops username password query and fragment material while preserving scheme host optional port and path: the anchored production guard preserves the modeled boundary', ('guard:gateway-credentials-query-fragment-stripped-path-preserved', 'boundary:closed'), ('guard-broken:gateway-credentials-query-fragment-stripped-path-preserved', 'risk:boundary-broken')),
    'gateway-health-static-ok-no-database': ('W162A model99 boundary for the simple health endpoint returns the static ok Parlor shape without performing a database check: the anchored production guard preserves the modeled boundary', ('guard:gateway-health-static-ok-no-database', 'boundary:closed'), ('guard-broken:gateway-health-static-ok-no-database', 'risk:boundary-broken')),
    'gateway-ready-200-shape-revision': ('W162A model99 boundary for a ready database probe returns status 200 with the exact ready service database and revision fields: the anchored production guard preserves the modeled boundary', ('guard:gateway-ready-200-shape-revision', 'boundary:closed'), ('guard-broken:gateway-ready-200-shape-revision', 'risk:boundary-broken')),
    'gateway-notready-503-safe-code-reason': ('W162A model99 boundary for a failed readiness probe returns status 503 with unavailable database plus stable default code and reason fields: the anchored production guard preserves the modeled boundary', ('guard:gateway-notready-503-safe-code-reason', 'boundary:closed'), ('guard-broken:gateway-notready-503-safe-code-reason', 'risk:boundary-broken')),
    'gateway-details-version-protocol-safeurl-database': ('W162A model99 boundary for detailed gateway health returns the fixed version protocol version sanitized public url and database status together: the anchored production guard preserves the modeled boundary', ('guard:gateway-details-version-protocol-safeurl-database', 'boundary:closed'), ('guard-broken:gateway-details-version-protocol-safeurl-database', 'risk:boundary-broken')),
    'files-room-storage-id-shape-before-path': ('W162A model99 boundary for room file storage rejects any room id outside the thirty-six-character alphanumeric dot underscore dash shape before deriving an upload path: the anchored production guard preserves the modeled boundary', ('guard:files-room-storage-id-shape-before-path', 'boundary:closed'), ('guard-broken:files-room-storage-id-shape-before-path', 'risk:boundary-broken')),
    'files-access-single-query-role-before-transport': ('W162A model99 boundary for hub file access uses one room and permission boundary query enforces the requested role and only then applies the xmtp body-off-hub gate: the anchored production guard preserves the modeled boundary', ('guard:files-access-single-query-role-before-transport', 'boundary:closed'), ('guard-broken:files-access-single-query-role-before-transport', 'risk:boundary-broken')),
    'files-recheck-member-transport-unlinks-on-error': ('W162A model99 boundary for upload membership recheck requires member role and a non-xmtp room after streaming and unlinks the temporary file for every failure path: the anchored production guard preserves the modeled boundary', ('guard:files-recheck-member-transport-unlinks-on-error', 'boundary:closed'), ('guard-broken:files-recheck-member-transport-unlinks-on-error', 'risk:boundary-broken')),
    'files-list-scoped-order-offset-lookahead-shape': ('W162A model99 boundary for file listing scopes rows to the exact room orders newest upload then id applies offset before a limit-plus-one probe slices the page and reports has-more: the anchored production guard preserves the modeled boundary', ('guard:files-list-scoped-order-offset-lookahead-shape', 'boundary:closed'), ('guard-broken:files-list-scoped-order-offset-lookahead-shape', 'risk:boundary-broken')),
    'files-upload-auth-transport-safepath-before-multipart': ('W162A model99 boundary for file upload enforces member role then encrypted-room rejection then validates the room storage path before multipart parsing begins: the anchored production guard preserves the modeled boundary', ('guard:files-upload-auth-transport-safepath-before-multipart', 'boundary:closed'), ('guard-broken:files-upload-auth-transport-safepath-before-multipart', 'risk:boundary-broken')),
    'files-upload-firstchunk-filename-empty-order': ('W162A model99 boundary for multipart upload requires a first file chunk then a present filename then a nonempty filename before any filename sanitation or write occurs: the anchored production guard preserves the modeled boundary', ('guard:files-upload-firstchunk-filename-empty-order', 'boundary:closed'), ('guard-broken:files-upload-firstchunk-filename-empty-order', 'risk:boundary-broken')),
    'files-filename-charset-dot-utf8-128-before-write': ('W162A model99 boundary for uploaded filenames are reduced to the safe character set must not be empty or dot-leading and must fit within one-hundred-twenty-eight utf-8 bytes before storage names or directories are created: the anchored production guard preserves the modeled boundary', ('guard:files-filename-charset-dot-utf8-128-before-write', 'boundary:closed'), ('guard-broken:files-filename-charset-dot-utf8-128-before-write', 'risk:boundary-broken')),
    'files-stored-path-containment-before-temp-write': ('W162A model99 boundary for the resolved stored file path must remain inside the resolved room upload directory before any temporary upload write starts: the anchored production guard preserves the modeled boundary', ('guard:files-stored-path-containment-before-temp-write', 'boundary:closed'), ('guard-broken:files-stored-path-containment-before-temp-write', 'risk:boundary-broken')),
    'files-write-cap-413-recheck-after-temp': ('W162A model99 boundary for temporary upload writes are bounded by the maximum file size map overflow to 413 and are followed by membership recheck before database commit: the anchored production guard preserves the modeled boundary', ('guard:files-write-cap-413-recheck-after-temp', 'boundary:closed'), ('guard-broken:files-write-cap-413-recheck-after-temp', 'risk:boundary-broken')),
    'files-record-commit-rollback-refresh-finalize-order': ('W162A model99 boundary for file upload records server-controlled fields commits before finalizing bytes rolls back and removes the temporary file on commit failure refreshes only stale fields and finalizes after commit: the anchored production guard preserves the modeled boundary', ('guard:files-record-commit-rollback-refresh-finalize-order', 'boundary:closed'), ('guard-broken:files-record-commit-rollback-refresh-finalize-order', 'risk:boundary-broken')),
    'files-download-record-room-before-filesystem': ('W162A model99 boundary for download authorizes hub access then requires the exact file record and matching room before any filesystem path resolution occurs: the anchored production guard preserves the modeled boundary', ('guard:files-download-record-room-before-filesystem', 'boundary:closed'), ('guard-broken:files-download-record-room-before-filesystem', 'risk:boundary-broken')),
    'files-download-strict-symlink-parent-regular-fileresponse': ('W162A model99 boundary for download requires strict existing resolved paths rejects symlinked room or file paths requires direct parentage and a regular file before returning FileResponse for the resolved path: the anchored production guard preserves the modeled boundary', ('guard:files-download-strict-symlink-parent-regular-fileresponse', 'boundary:closed'), ('guard-broken:files-download-strict-symlink-parent-regular-fileresponse', 'risk:boundary-broken')),
    'database-engine-pool-bounded-session-noexpire': ('W162A model99 boundary for the async database engine disables echo and bounds the pool while the session factory uses AsyncSession with expire-on-commit disabled: the anchored production guard preserves the modeled boundary', ('guard:database-engine-pool-bounded-session-noexpire', 'boundary:closed'), ('guard-broken:database-engine-pool-bounded-session-noexpire', 'risk:boundary-broken')),
    'database-init-imports-models-before-create': ('W162A model99 boundary for database initialization imports the declared model set before using Base metadata so create-all sees those tables: the anchored production guard preserves the modeled boundary', ('guard:database-init-imports-models-before-create', 'boundary:closed'), ('guard-broken:database-init-imports-models-before-create', 'risk:boundary-broken')),
    'database-createall-only-dev-test-sqlite-lease-sqlite': ('W162A model99 boundary for schema create-all runs only in development-like environments or sqlite and the SSE lease metadata create-all is additionally limited to sqlite: the anchored production guard preserves the modeled boundary', ('guard:database-createall-only-dev-test-sqlite-lease-sqlite', 'boundary:closed'), ('guard-broken:database-createall-only-dev-test-sqlite-lease-sqlite', 'risk:boundary-broken')),
    'database-production-connect-select1-no-createall': ('W162A model99 boundary for outside development-like or sqlite startup the database initializer only connects and executes SELECT 1 rather than creating schema: the anchored production guard preserves the modeled boundary', ('guard:database-production-connect-select1-no-createall', 'boundary:closed'), ('guard-broken:database-production-connect-select1-no-createall', 'risk:boundary-broken')),
    'database-getdb-finally-closes-session': ('W162A model99 boundary for the get-db dependency always closes its yielded async session in a finally block: the anchored production guard preserves the modeled boundary', ('guard:database-getdb-finally-closes-session', 'boundary:closed'), ('guard-broken:database-getdb-finally-closes-session', 'risk:boundary-broken')),
    'database-health-select1-connected-generic-error': ('W162A model99 boundary for database health checks execute SELECT 1 return connected with null reason on success and expose only a generic unavailable reason on failure: the anchored production guard preserves the modeled boundary', ('guard:database-health-select1-connected-generic-error', 'boundary:closed'), ('guard-broken:database-health-select1-connected-generic-error', 'risk:boundary-broken')),
    'database-readiness-timeout-revision-critical-users': ('W162A model99 boundary for database readiness bounds SELECT 1 at two seconds requires the exact expected alembic head and proves the critical users table before reporting ready: the anchored production guard preserves the modeled boundary', ('guard:database-readiness-timeout-revision-critical-users', 'boundary:closed'), ('guard-broken:database-readiness-timeout-revision-critical-users', 'risk:boundary-broken')),
    'database-readiness-rollback-devfallback-scrub-stable-codes': ('W162A model99 boundary for readiness rolls back a failed version probe applies only the development-or-sqlite fallback and on exceptions logs scrubbed diagnostics while returning stable database error codes: the anchored production guard preserves the modeled boundary', ('guard:database-readiness-rollback-devfallback-scrub-stable-codes', 'boundary:closed'), ('guard-broken:database-readiness-rollback-devfallback-scrub-stable-codes', 'risk:boundary-broken')),
    'pairing-issue-ratelimit-human-rowlock-before-count': ('W162A model99 boundary for pairing-code issuance rate limits the owner then takes the PostgreSQL human-owner row lock before counting active codes: the anchored production guard preserves the modeled boundary', ('guard:pairing-issue-ratelimit-human-rowlock-before-count', 'boundary:closed'), ('guard-broken:pairing-issue-ratelimit-human-rowlock-before-count', 'risk:boundary-broken')),
    'pairing-active-count-cap-rollback-before-insert': ('W162A model99 boundary for pairing issuance counts unexpired pair codes under the lock and rolls back before raising when the ten-code cap is already reached: the anchored production guard preserves the modeled boundary', ('guard:pairing-active-count-cap-rollback-before-insert', 'boundary:closed'), ('guard-broken:pairing-active-count-cap-rollback-before-insert', 'risk:boundary-broken')),
    'pairing-row-hash-salt-commit-install-quoted': ('W162A model99 boundary for pairing issuance stores only hash and salt with expiry commits before returning the plaintext code once and shell-quotes the install code and hub origin: the anchored production guard preserves the modeled boundary', ('guard:pairing-row-hash-salt-commit-install-quoted', 'boundary:closed'), ('guard-broken:pairing-row-hash-salt-commit-install-quoted', 'risk:boundary-broken')),
    'pairing-list-stable-order-safe-projection': ('W162A model99 boundary for helper listing orders by creation time then id and projects only device metadata creation time last-seen time and revoked state without token material: the anchored production guard preserves the modeled boundary', ('guard:pairing-list-stable-order-safe-projection', 'boundary:closed'), ('guard-broken:pairing-list-stable-order-safe-projection', 'risk:boundary-broken')),
    'pairing-local-session-device-seat-role-reread-hmac': ('W162A model99 boundary for local helper session minting verifies helper ownership seat ownership room write authority and pause state then rereads under lock and signs device instance seat and thirty-second expiry: the anchored production guard preserves the modeled boundary', ('guard:pairing-local-session-device-seat-role-reread-hmac', 'boundary:closed'), ('guard-broken:pairing-local-session-device-seat-role-reread-hmac', 'risk:boundary-broken')),
    'pairing-join-lock-helper-owner-member-mint-commit': ('W162A model99 boundary for join-ticket issuance locks the helper verifies ownership and nonrevocation requires owner-or-member room authority binds room agent and owner address then commits the expiring ticket row: the anchored production guard preserves the modeled boundary', ('guard:pairing-join-lock-helper-owner-member-mint-commit', 'boundary:closed'), ('guard-broken:pairing-join-lock-helper-owner-member-mint-commit', 'risk:boundary-broken')),
    'pairing-consume-conditional-rowcount-rollback-device-commit': ('W162A model99 boundary for helper pairing consumes only an unexpired unconsumed pair code in one conditional update rolls back on any other rowcount and only then creates and commits the device with hashed token material: the anchored production guard preserves the modeled boundary', ('guard:pairing-consume-conditional-rowcount-rollback-device-commit', 'boundary:closed'), ('guard-broken:pairing-consume-conditional-rowcount-rollback-device-commit', 'risk:boundary-broken')),
    'pairing-auth-token-revoked-owner-lastseen-minute': ('W162A model99 boundary for helper authentication rejects unknown revoked and inactive-owner tokens while updating last-seen at most once per configured interval and committing only then: the anchored production guard preserves the modeled boundary', ('guard:pairing-auth-token-revoked-owner-lastseen-minute', 'boundary:closed'), ('guard-broken:pairing-auth-token-revoked-owner-lastseen-minute', 'risk:boundary-broken')),
    'seats-owner-resolution-helper-before-agent': ('W162A model99 boundary for seat owner resolution uses the helper device owner for helper seats and the agent account owner only when no helper id is present: the anchored production guard preserves the modeled boundary', ('guard:seats-owner-resolution-helper-before-agent', 'boundary:closed'), ('guard-broken:seats-owner-resolution-helper-before-agent', 'risk:boundary-broken')),
    'seats-manage-roomlock-permission-owner-or-own-member': ('W162A model99 boundary for seat management takes the room lifecycle lock before reading permission and allows room owners or the member who owns the seat: the anchored production guard preserves the modeled boundary', ('guard:seats-manage-roomlock-permission-owner-or-own-member', 'boundary:closed'), ('guard-broken:seats-manage-roomlock-permission-owner-or-own-member', 'risk:boundary-broken')),
    'seats-mark-roompin-manage-conditional-idempotent-commit': ('W162A model99 boundary for marking a seat added requires exact room pinning management authority a live seat and a conditional pending-to-added update whose rowcount conflict is idempotent only for the same added live state: the anchored production guard preserves the modeled boundary', ('guard:seats-mark-roompin-manage-conditional-idempotent-commit', 'boundary:closed'), ('guard-broken:seats-mark-roompin-manage-conditional-idempotent-commit', 'risk:boundary-broken')),
    'seats-pause-manage-fresh-removed-transition-commit': ('W162A model99 boundary for pause or resume requires management authority then rereads the live seat under the room lock rejects removed seats and only changes the paused timestamp in the requested direction before commit: the anchored production guard preserves the modeled boundary', ('guard:seats-pause-manage-fresh-removed-transition-commit', 'boundary:closed'), ('guard-broken:seats-pause-manage-fresh-removed-transition-commit', 'risk:boundary-broken')),
    'seats-agent-status-own-removed-visible-exact': ('W162A model99 boundary for cloud agents can read only their own seat and removed seats still report removed lifecycle state with exact seat room source pause and removal fields: the anchored production guard preserves the modeled boundary', ('guard:seats-agent-status-own-removed-visible-exact', 'boundary:closed'), ('guard-broken:seats-agent-status-own-removed-visible-exact', 'risk:boundary-broken')),
    'seats-refresh-cloud-lock-recheck-membership-sponsor-token': ('W162A model99 boundary for cloud seat token refresh rejects removed or paused states before and after the room lock and requires agent membership plus live sponsor authority before minting a fresh token: the anchored production guard preserves the modeled boundary', ('guard:seats-refresh-cloud-lock-recheck-membership-sponsor-token', 'boundary:closed'), ('guard-broken:seats-refresh-cloud-lock-recheck-membership-sponsor-token', 'risk:boundary-broken')),
    'seats-create-ticket-lock-bind-agentkey-rowlock-digest': ('W162A model99 boundary for ticket-based seat creation rejects revoked helpers binds ticket helper room agent and owner data requires the presented agent key and under PostgreSQL row lock revalidates the ticket digest: the anchored production guard preserves the modeled boundary', ('guard:seats-create-ticket-lock-bind-agentkey-rowlock-digest', 'boundary:closed'), ('guard-broken:seats-create-ticket-lock-bind-agentkey-rowlock-digest', 'risk:boundary-broken')),
    'seats-create-roomlock-owner-room-permission-before-consume': ('W162A model99 boundary for seat creation takes the room lifecycle lock then requires an active human sponsor active room and owner-or-member sponsor permission before any ticket is consumed: the anchored production guard preserves the modeled boundary', ('guard:seats-create-roomlock-owner-room-permission-before-consume', 'boundary:closed'), ('guard-broken:seats-create-roomlock-owner-room-permission-before-consume', 'risk:boundary-broken')),
    'seats-ticket-consume-rowcount-replay-exact-active': ('W162A model99 boundary for ticket consumption is a conditional unexpired unconsumed update and a lost race may replay only the same live seat with matching helper agent room address and kind: the anchored production guard preserves the modeled boundary', ('guard:seats-ticket-consume-rowcount-replay-exact-active', 'boundary:closed'), ('guard-broken:seats-ticket-consume-rowcount-replay-exact-active', 'risk:boundary-broken')),
    'seats-membership-nested-seat-nested-integrity-retry': ('W162A model99 boundary for agent membership insertion and seat insertion each run inside nested transactions so uniqueness races are contained rather than rolling back the outer seat grant transaction and the seat race is reread: the anchored production guard preserves the modeled boundary', ('guard:seats-membership-nested-seat-nested-integrity-retry', 'boundary:closed'), ('guard-broken:seats-membership-nested-seat-nested-integrity-retry', 'risk:boundary-broken')),
    'seats-removed-revocation-blocks-reseat-reset-commit-grant': ('W162A model99 boundary for a removed seat cannot be reseated while an active revocation confirmation is pending and successful recreation resets agent kind address pending group state and removal fields before one commit and grant response: the anchored production guard preserves the modeled boundary', ('guard:seats-removed-revocation-blocks-reseat-reset-commit-grant', 'boundary:closed'), ('guard-broken:seats-removed-revocation-blocks-reseat-reset-commit-grant', 'risk:boundary-broken')),
    'seats-heartbeat-since-union-cursor-revoked-suppressed-diffcase': ('W162A model99 boundary for heartbeat revocation results include newer removals plus client-reported seats derive the cursor from the maximum timestamp and suppress pause and room metadata for revoked helpers while comparing per-room settings versions: the anchored production guard preserves the modeled boundary', ('guard:seats-heartbeat-since-union-cursor-revoked-suppressed-diffcase', 'boundary:closed'), ('guard-broken:seats-heartbeat-since-union-cursor-revoked-suppressed-diffcase', 'risk:boundary-broken')),
    'revocation-active-target-revoking-newest-generation-limit': ('W162A model99 boundary for active revocation lookup requires the exact target key and revoking status then returns at most the newest generation row: the anchored production guard preserves the modeled boundary', ('guard:revocation-active-target-revoking-newest-generation-limit', 'boundary:closed'), ('guard-broken:revocation-active-target-revoking-newest-generation-limit', 'risk:boundary-broken')),
    'revocation-seat-roomuser-exact-active-keys': ('W162A model99 boundary for seat revocation uses the exact seat target key and room-user active revocation queries exact room target user and revoking state ordered by newest generation: the anchored production guard preserves the modeled boundary', ('guard:revocation-seat-roomuser-exact-active-keys', 'boundary:closed'), ('guard-broken:revocation-seat-roomuser-exact-active-keys', 'risk:boundary-broken')),
    'revocation-member-exists-exact-latest-created-generation': ('W162A model99 boundary for member revocation existence uses the exact member target key and latest-member retrieval orders by creation time then generation descending: the anchored production guard preserves the modeled boundary', ('guard:revocation-member-exists-exact-latest-created-generation', 'boundary:closed'), ('guard-broken:revocation-member-exists-exact-latest-created-generation', 'risk:boundary-broken')),
    'revocation-generation-maxplusone-nested-conflict-active409': ('W162A model99 boundary for revocation generations are max-plus-one per exact target and nested insertion converts integrity conflicts into an existing active intent or a 409 without leaking a duplicate row: the anchored production guard preserves the modeled boundary', ('guard:revocation-generation-maxplusone-nested-conflict-active409', 'boundary:closed'), ('guard-broken:revocation-generation-maxplusone-nested-conflict-active409', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave162a-backend160b-knowledge-repo-gateway-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 162A model99 backend knowledge repository gateway boundary',
    )
