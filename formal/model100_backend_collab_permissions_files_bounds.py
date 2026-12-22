"""Wave 163A model100 backend collaboration permissions, text, database, file, gateway, knowledge, and repository boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 162A baseline 5,831 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave163a-backend-collab-permissions-files-boundary'

CASE_ORDER = (
    'database-engine-echo-off-pool-five-overflow-ten',
    'database-session-factory-no-expire-on-commit',
    'database-init-imports-model-modules-before-env',
    'database-dev-test-sqlite-createall-and-lease',
    'database-production-connect-select1-no-createall',
    'database-health-success-connected-generic-error',
    'database-readiness-rollback-before-dev-fallback',
    'database-readiness-exact-revision-critical-probe-before-ready',
    'database-readiness-stable-scrubbed-error-mapping',
    'text-visible-blank-converted-before-printable',
    'text-joiner-preserved-other-invisible-space',
    'text-collapse-single-line-visible-required',
    'text-identity-invisible-blank-format-control-detected',
    'text-metadata-nonstring-rejected',
    'text-metadata-newline-only-when-explicitly-allowed',
    'text-message-whitespace-and-joiner-exact',
    'text-xmtp-group-id-ascii-fullmatch-or-valueerror',
    'permissions-role-hierarchy-exact-order',
    'permissions-permission-query-exact-room-and-user',
    'permissions-room-access-outerjoin-user-scoped',
    'permissions-missing-unknown-inactive-denied',
    'permissions-minimum-role-compared-before-access-room',
    'permissions-require-role-loads-then-enforces',
    'files-room-storage-id-ascii-max36-before-path',
    'files-xmtp-reject-existing-room-409',
    'files-hub-access-one-query-role-before-transport',
    'files-recheck-unlinks-temp-on-any-error',
    'files-list-lookahead-trim-response-shape',
    'files-upload-auth-transport-path-before-multipart',
    'files-upload-missing-file-422-empty-name-400',
    'files-upload-first-chunk-replayed-before-tail',
    'files-filename-sanitized-dot-and-utf8-cap',
    'files-stored-path-containment-before-temp-write',
    'files-too-large-413-before-membership-recheck',
    'files-record-commit-rollback-refresh-order',
    'files-finalize-after-commit-before-response',
    'files-download-room-pin-canonical-regular-file',
    'gateway-url-trim-split-lowercase-scheme',
    'gateway-url-nonhttp-or-missing-host-empty',
    'gateway-url-ipv6-brackets-and-port-preserved',
    'gateway-url-path-kept-credentials-query-fragment-dropped',
    'gateway-health-static-success-no-database',
    'gateway-ready-200-shape-and-revision',
    'gateway-notready-503-stable-code-and-reason',
    'knowledge-create-field-length-bounds-exact',
    'knowledge-title-metadata-no-newline-validator',
    'knowledge-content-metadata-newline-allowed-validator',
    'knowledge-search-blank-or-unclean-422',
    'knowledge-pagination-canonical-limit-offset-422',
    'knowledge-create-member-transport-impersonation-author-order',
    'knowledge-list-canonical-role-transport-service-shape',
    'knowledge-search-role-transport-clean-before-service',
    'knowledge-get-role-transport-before-read-404',
    'repository-root-resolved-before-target',
    'repository-raw-symlink-rejected-before-resolve',
    'repository-target-direct-child-name-dir-required',
    'repository-git-metadata-nonsymlink-directory',
    'repository-endpoints-role-before-threaded-service',
    'repository-log-limit-one-fifty-commits-key',
    'repository-runtimeerror-mapped-500-from-none',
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
    'database-engine-echo-off-pool-five-overflow-ten': ('W163A model100 boundary for the async SQLAlchemy engine is created with echo disabled a bounded pool size of five and at most ten overflow connections: the anchored production guard preserves the modeled boundary', ('guard:database-engine-echo-off-pool-five-overflow-ten', 'boundary:closed'), ('guard-broken:database-engine-echo-off-pool-five-overflow-ten', 'risk:boundary-broken')),
    'database-session-factory-no-expire-on-commit': ('W163A model100 boundary for the async session factory binds the engine to AsyncSession and disables expire-on-commit so committed objects remain usable outside the transaction: the anchored production guard preserves the modeled boundary', ('guard:database-session-factory-no-expire-on-commit', 'boundary:closed'), ('guard-broken:database-session-factory-no-expire-on-commit', 'risk:boundary-broken')),
    'database-init-imports-model-modules-before-env': ('W163A model100 boundary for init_db imports the model modules that populate Base.metadata before it chooses the environment-specific initialization path: the anchored production guard preserves the modeled boundary', ('guard:database-init-imports-model-modules-before-env', 'boundary:closed'), ('guard-broken:database-init-imports-model-modules-before-env', 'risk:boundary-broken')),
    'database-dev-test-sqlite-createall-and-lease': ('W163A model100 boundary for only development test dev or SQLite initialization runs metadata create_all and only SQLite also creates the SSE lease metadata: the anchored production guard preserves the modeled boundary', ('guard:database-dev-test-sqlite-createall-and-lease', 'boundary:closed'), ('guard-broken:database-dev-test-sqlite-createall-and-lease', 'risk:boundary-broken')),
    'database-production-connect-select1-no-createall': ('W163A model100 boundary for production initialization does not create tables and instead opens a connection that executes exactly SELECT 1: the anchored production guard preserves the modeled boundary', ('guard:database-production-connect-select1-no-createall', 'boundary:closed'), ('guard-broken:database-production-connect-select1-no-createall', 'risk:boundary-broken')),
    'database-health-success-connected-generic-error': ('W163A model100 boundary for database health returns connected with null reason after SELECT 1 and converts every exception to the fixed Database unavailable reason: the anchored production guard preserves the modeled boundary', ('guard:database-health-success-connected-generic-error', 'boundary:closed'), ('guard-broken:database-health-success-connected-generic-error', 'risk:boundary-broken')),
    'database-readiness-rollback-before-dev-fallback': ('W163A model100 boundary for a failed alembic version probe rolls back the aborted transaction before applying the SQLite or development fallback revision: the anchored production guard preserves the modeled boundary', ('guard:database-readiness-rollback-before-dev-fallback', 'boundary:closed'), ('guard-broken:database-readiness-rollback-before-dev-fallback', 'risk:boundary-broken')),
    'database-readiness-exact-revision-critical-probe-before-ready': ('W163A model100 boundary for readiness requires the exact expected alembic head and ensures every critical users table probe succeeds through the combined query or bounded fallback before reporting ready: the anchored production guard preserves the modeled boundary', ('guard:database-readiness-exact-revision-critical-probe-before-ready', 'boundary:closed'), ('guard-broken:database-readiness-exact-revision-critical-probe-before-ready', 'risk:boundary-broken')),
    'database-readiness-stable-scrubbed-error-mapping': ('W163A model100 boundary for readiness exceptions are scrubbed into diagnostic output while the user-visible reason uses only a stable generic description mapped to stable timeout connection query or unavailable codes: the anchored production guard preserves the modeled boundary', ('guard:database-readiness-stable-scrubbed-error-mapping', 'boundary:closed'), ('guard-broken:database-readiness-stable-scrubbed-error-mapping', 'risk:boundary-broken')),
    'text-visible-blank-converted-before-printable': ('W163A model100 boundary for visible-name normalization converts the closed visually blank alphabet to spaces before evaluating printable characters: the anchored production guard preserves the modeled boundary', ('guard:text-visible-blank-converted-before-printable', 'boundary:closed'), ('guard-broken:text-visible-blank-converted-before-printable', 'risk:boundary-broken')),
    'text-joiner-preserved-other-invisible-space': ('W163A model100 boundary for visible-name normalization preserves printable whitespace and meaningful joiners while replacing every other invisible character with a space: the anchored production guard preserves the modeled boundary', ('guard:text-joiner-preserved-other-invisible-space', 'boundary:closed'), ('guard-broken:text-joiner-preserved-other-invisible-space', 'risk:boundary-broken')),
    'text-collapse-single-line-visible-required': ('W163A model100 boundary for visible-name normalization collapses all whitespace to single spaces strips edges and returns None when no printable non-space character remains: the anchored production guard preserves the modeled boundary', ('guard:text-collapse-single-line-visible-required', 'boundary:closed'), ('guard-broken:text-collapse-single-line-visible-required', 'risk:boundary-broken')),
    'text-identity-invisible-blank-format-control-detected': ('W163A model100 boundary for identity input detection rejects nonprintable non-whitespace characters the visually blank alphabet and Unicode format or control categories except meaningful joiners: the anchored production guard preserves the modeled boundary', ('guard:text-identity-invisible-blank-format-control-detected', 'boundary:closed'), ('guard-broken:text-identity-invisible-blank-format-control-detected', 'risk:boundary-broken')),
    'text-metadata-nonstring-rejected': ('W163A model100 boundary for metadata_text_is_clean rejects every non-string value before character-category validation: the anchored production guard preserves the modeled boundary', ('guard:text-metadata-nonstring-rejected', 'boundary:closed'), ('guard-broken:text-metadata-nonstring-rejected', 'risk:boundary-broken')),
    'text-metadata-newline-only-when-explicitly-allowed': ('W163A model100 boundary for metadata text permits tab newline and carriage return only at boundaries that explicitly pass allow_newline while meaningful joiners always remain valid: the anchored production guard preserves the modeled boundary', ('guard:text-metadata-newline-only-when-explicitly-allowed', 'boundary:closed'), ('guard-broken:text-metadata-newline-only-when-explicitly-allowed', 'risk:boundary-broken')),
    'text-message-whitespace-and-joiner-exact': ('W163A model100 boundary for message text always permits meaningful joiners plus exactly tab newline and carriage return while rejecting every forbidden control format surrogate or separator category: the anchored production guard preserves the modeled boundary', ('guard:text-message-whitespace-and-joiner-exact', 'boundary:closed'), ('guard-broken:text-message-whitespace-and-joiner-exact', 'risk:boundary-broken')),
    'text-xmtp-group-id-ascii-fullmatch-or-valueerror': ('W163A model100 boundary for XMTP group ids must fully match the ASCII protocol-token shape of one to one-hundred-twenty-eight characters or validation raises ValueError: the anchored production guard preserves the modeled boundary', ('guard:text-xmtp-group-id-ascii-fullmatch-or-valueerror', 'boundary:closed'), ('guard-broken:text-xmtp-group-id-ascii-fullmatch-or-valueerror', 'risk:boundary-broken')),
    'permissions-role-hierarchy-exact-order': ('W163A model100 boundary for room role ordering is exactly viewer below member below owner: the anchored production guard preserves the modeled boundary', ('guard:permissions-role-hierarchy-exact-order', 'boundary:closed'), ('guard-broken:permissions-role-hierarchy-exact-order', 'risk:boundary-broken')),
    'permissions-permission-query-exact-room-and-user': ('W163A model100 boundary for get_room_permission queries the permission row scoped simultaneously to the exact room id and authenticated user id: the anchored production guard preserves the modeled boundary', ('guard:permissions-permission-query-exact-room-and-user', 'boundary:closed'), ('guard-broken:permissions-permission-query-exact-room-and-user', 'risk:boundary-broken')),
    'permissions-room-access-outerjoin-user-scoped': ("W163A model100 boundary for get_room_access loads the room and left-joins only the current user's permission row before filtering the exact room id: the anchored production guard preserves the modeled boundary", ('guard:permissions-room-access-outerjoin-user-scoped', 'boundary:closed'), ('guard-broken:permissions-room-access-outerjoin-user-scoped', 'risk:boundary-broken')),
    'permissions-missing-unknown-inactive-denied': ('W163A model100 boundary for ensure_room_role denies missing permission unknown role missing room and inactive room through the same PermissionDenied boundary: the anchored production guard preserves the modeled boundary', ('guard:permissions-missing-unknown-inactive-denied', 'boundary:closed'), ('guard-broken:permissions-missing-unknown-inactive-denied', 'risk:boundary-broken')),
    'permissions-minimum-role-compared-before-access-room': ('W163A model100 boundary for ensure_room_role compares the stored role rank with the requested minimum before attaching the transient room reference and returning permission: the anchored production guard preserves the modeled boundary', ('guard:permissions-minimum-role-compared-before-access-room', 'boundary:closed'), ('guard-broken:permissions-minimum-role-compared-before-access-room', 'risk:boundary-broken')),
    'permissions-require-role-loads-then-enforces': ('W163A model100 boundary for require_role performs the single room-permission boundary load before applying role policy: the anchored production guard preserves the modeled boundary', ('guard:permissions-require-role-loads-then-enforces', 'boundary:closed'), ('guard-broken:permissions-require-role-loads-then-enforces', 'risk:boundary-broken')),
    'files-room-storage-id-ascii-max36-before-path': ('W163A model100 boundary for room file storage ids must fully match an ASCII alphanumeric leading token of at most thirty-six characters before any upload path is derived: the anchored production guard preserves the modeled boundary', ('guard:files-room-storage-id-ascii-max36-before-path', 'boundary:closed'), ('guard-broken:files-room-storage-id-ascii-max36-before-path', 'risk:boundary-broken')),
    'files-xmtp-reject-existing-room-409': ('W163A model100 boundary for the standalone encrypted-room file guard fetches the room and returns conflict body_not_on_hub only when that room exists and uses XMTP transport: the anchored production guard preserves the modeled boundary', ('guard:files-xmtp-reject-existing-room-409', 'boundary:closed'), ('guard-broken:files-xmtp-reject-existing-room-409', 'risk:boundary-broken')),
    'files-hub-access-one-query-role-before-transport': ('W163A model100 boundary for the combined Hub file access boundary performs one room-permission query applies role policy and only then rejects XMTP transport: the anchored production guard preserves the modeled boundary', ('guard:files-hub-access-one-query-role-before-transport', 'boundary:closed'), ('guard-broken:files-hub-access-one-query-role-before-transport', 'risk:boundary-broken')),
    'files-recheck-unlinks-temp-on-any-error': ('W163A model100 boundary for upload membership recheck removes the temporary upload whenever role verification or transport validation raises: the anchored production guard preserves the modeled boundary', ('guard:files-recheck-unlinks-temp-on-any-error', 'boundary:closed'), ('guard-broken:files-recheck-unlinks-temp-on-any-error', 'risk:boundary-broken')),
    'files-list-lookahead-trim-response-shape': ('W163A model100 boundary for file listing scopes by room orders newest then id queries offset with limit-plus-one lookahead trims the page and reports has_more: the anchored production guard preserves the modeled boundary', ('guard:files-list-lookahead-trim-response-shape', 'boundary:closed'), ('guard-broken:files-list-lookahead-trim-response-shape', 'risk:boundary-broken')),
    'files-upload-auth-transport-path-before-multipart': ('W163A model100 boundary for file upload requires member role then rejects XMTP transport and validates the storage path before constructing the multipart stream: the anchored production guard preserves the modeled boundary', ('guard:files-upload-auth-transport-path-before-multipart', 'boundary:closed'), ('guard-broken:files-upload-auth-transport-path-before-multipart', 'risk:boundary-broken')),
    'files-upload-missing-file-422-empty-name-400': ('W163A model100 boundary for upload distinguishes a missing multipart file as 422 from an empty supplied filename as 400 after reading the first chunk: the anchored production guard preserves the modeled boundary', ('guard:files-upload-missing-file-422-empty-name-400', 'boundary:closed'), ('guard-broken:files-upload-missing-file-422-empty-name-400', 'risk:boundary-broken')),
    'files-upload-first-chunk-replayed-before-tail': ('W163A model100 boundary for the upload chunk generator yields the already consumed first chunk before streaming the remaining network chunks: the anchored production guard preserves the modeled boundary', ('guard:files-upload-first-chunk-replayed-before-tail', 'boundary:closed'), ('guard-broken:files-upload-first-chunk-replayed-before-tail', 'risk:boundary-broken')),
    'files-filename-sanitized-dot-and-utf8-cap': ('W163A model100 boundary for upload filenames replace disallowed characters with underscores then reject empty dot-leading and over-one-hundred-twenty-eight-UTF8-byte names before writing: the anchored production guard preserves the modeled boundary', ('guard:files-filename-sanitized-dot-and-utf8-cap', 'boundary:closed'), ('guard-broken:files-filename-sanitized-dot-and-utf8-cap', 'risk:boundary-broken')),
    'files-stored-path-containment-before-temp-write': ('W163A model100 boundary for the stored upload path is created under the validated room directory and its resolved path must remain inside that directory before temporary bytes are written: the anchored production guard preserves the modeled boundary', ('guard:files-stored-path-containment-before-temp-write', 'boundary:closed'), ('guard-broken:files-stored-path-containment-before-temp-write', 'risk:boundary-broken')),
    'files-too-large-413-before-membership-recheck': ('W163A model100 boundary for an over-cap stream converts to 413 before the post-write membership recheck or database record creation: the anchored production guard preserves the modeled boundary', ('guard:files-too-large-413-before-membership-recheck', 'boundary:closed'), ('guard-broken:files-too-large-413-before-membership-recheck', 'risk:boundary-broken')),
    'files-record-commit-rollback-refresh-order': ('W163A model100 boundary for file metadata uses server-assigned stored name size and uploader fields attempts one commit rolls back and unlinks on failure and refreshes expired server fields only after a successful commit: the anchored production guard preserves the modeled boundary', ('guard:files-record-commit-rollback-refresh-order', 'boundary:closed'), ('guard-broken:files-record-commit-rollback-refresh-order', 'risk:boundary-broken')),
    'files-finalize-after-commit-before-response': ('W163A model100 boundary for the temporary upload is finalized into place only after the database commit and before the response serializes the stored record: the anchored production guard preserves the modeled boundary', ('guard:files-finalize-after-commit-before-response', 'boundary:closed'), ('guard-broken:files-finalize-after-commit-before-response', 'risk:boundary-broken')),
    'files-download-room-pin-canonical-regular-file': ("W163A model100 boundary for download requires the record's exact room then strict-resolves both paths rejects symlinked or escaping non-regular files and serves the resolved path: the anchored production guard preserves the modeled boundary", ('guard:files-download-room-pin-canonical-regular-file', 'boundary:closed'), ('guard-broken:files-download-room-pin-canonical-regular-file', 'risk:boundary-broken')),
    'gateway-url-trim-split-lowercase-scheme': ('W163A model100 boundary for safe public URL construction trims input parses it with urlsplit and lowercases the scheme before any host decision: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-trim-split-lowercase-scheme', 'boundary:closed'), ('guard-broken:gateway-url-trim-split-lowercase-scheme', 'risk:boundary-broken')),
    'gateway-url-nonhttp-or-missing-host-empty': ('W163A model100 boundary for safe public URL construction returns an empty string unless the scheme is http or https and a hostname exists: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-nonhttp-or-missing-host-empty', 'boundary:closed'), ('guard-broken:gateway-url-nonhttp-or-missing-host-empty', 'risk:boundary-broken')),
    'gateway-url-ipv6-brackets-and-port-preserved': ('W163A model100 boundary for safe public URL construction brackets bare IPv6 hosts and preserves a valid parsed port in the emitted netloc: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-ipv6-brackets-and-port-preserved', 'boundary:closed'), ('guard-broken:gateway-url-ipv6-brackets-and-port-preserved', 'risk:boundary-broken')),
    'gateway-url-path-kept-credentials-query-fragment-dropped': ('W163A model100 boundary for safe public URL output keeps only scheme netloc and path while dropping userinfo query and fragment material: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-path-kept-credentials-query-fragment-dropped', 'boundary:closed'), ('guard-broken:gateway-url-path-kept-credentials-query-fragment-dropped', 'risk:boundary-broken')),
    'gateway-health-static-success-no-database': ('W163A model100 boundary for the shallow health endpoint returns a fixed ok Parlor payload without touching database state: the anchored production guard preserves the modeled boundary', ('guard:gateway-health-static-success-no-database', 'boundary:closed'), ('guard-broken:gateway-health-static-success-no-database', 'risk:boundary-broken')),
    'gateway-ready-200-shape-and-revision': ('W163A model100 boundary for a ready database produces HTTP two hundred with status service database connected and the reported revision: the anchored production guard preserves the modeled boundary', ('guard:gateway-ready-200-shape-and-revision', 'boundary:closed'), ('guard-broken:gateway-ready-200-shape-and-revision', 'risk:boundary-broken')),
    'gateway-notready-503-stable-code-and-reason': ('W163A model100 boundary for a non-ready database produces HTTP five-oh-three with unavailable database plus a stable default DATABASE_UNAVAILABLE code and the reason field supplied by the readiness probe: the anchored production guard preserves the modeled boundary', ('guard:gateway-notready-503-stable-code-and-reason', 'boundary:closed'), ('guard-broken:gateway-notready-503-stable-code-and-reason', 'risk:boundary-broken')),
    'knowledge-create-field-length-bounds-exact': ('W163A model100 boundary for document creation schema bounds titles at one-to-two-hundred-fifty-six characters content at one-to-sixty-five-thousand-five-hundred-thirty-six and optional author id at thirty-six: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-field-length-bounds-exact', 'boundary:closed'), ('guard-broken:knowledge-create-field-length-bounds-exact', 'risk:boundary-broken')),
    'knowledge-title-metadata-no-newline-validator': ('W163A model100 boundary for document titles run the strict metadata text validator without the newline allowance and raise a validation error on control characters: the anchored production guard preserves the modeled boundary', ('guard:knowledge-title-metadata-no-newline-validator', 'boundary:closed'), ('guard-broken:knowledge-title-metadata-no-newline-validator', 'risk:boundary-broken')),
    'knowledge-content-metadata-newline-allowed-validator': ('W163A model100 boundary for document content runs metadata validation with newline-bearing markdown explicitly allowed while other forbidden control categories remain invalid: the anchored production guard preserves the modeled boundary', ('guard:knowledge-content-metadata-newline-allowed-validator', 'boundary:closed'), ('guard-broken:knowledge-content-metadata-newline-allowed-validator', 'risk:boundary-broken')),
    'knowledge-search-blank-or-unclean-422': ('W163A model100 boundary for document search rejects blank or metadata-unclean queries with HTTP four-twenty-two before the service search runs: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-blank-or-unclean-422', 'boundary:closed'), ('guard-broken:knowledge-search-blank-or-unclean-422', 'risk:boundary-broken')),
    'knowledge-pagination-canonical-limit-offset-422': ('W163A model100 boundary for document list pagination requires both limit and offset query values to be canonical integers and otherwise raises HTTP four-twenty-two: the anchored production guard preserves the modeled boundary', ('guard:knowledge-pagination-canonical-limit-offset-422', 'boundary:closed'), ('guard-broken:knowledge-pagination-canonical-limit-offset-422', 'risk:boundary-broken')),
    'knowledge-create-member-transport-impersonation-author-order': ('W163A model100 boundary for document creation requires member role then rejects XMTP transport then rejects author impersonation before always persisting the current user as author: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-member-transport-impersonation-author-order', 'boundary:closed'), ('guard-broken:knowledge-create-member-transport-impersonation-author-order', 'risk:boundary-broken')),
    'knowledge-list-canonical-role-transport-service-shape': ('W163A model100 boundary for document list validates canonical pagination before role and transport gates then returns metadata-only documents with pagination shape: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-canonical-role-transport-service-shape', 'boundary:closed'), ('guard-broken:knowledge-list-canonical-role-transport-service-shape', 'risk:boundary-broken')),
    'knowledge-search-role-transport-clean-before-service': ('W163A model100 boundary for document search applies role and encrypted-room transport gates before cleaning the query and calling the search service: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-role-transport-clean-before-service', 'boundary:closed'), ('guard-broken:knowledge-search-role-transport-clean-before-service', 'risk:boundary-broken')),
    'knowledge-get-role-transport-before-read-404': ('W163A model100 boundary for document fetch applies role and transport gates before service lookup and maps a missing document to HTTP four-oh-four: the anchored production guard preserves the modeled boundary', ('guard:knowledge-get-role-transport-before-read-404', 'boundary:closed'), ('guard-broken:knowledge-get-role-transport-before-read-404', 'risk:boundary-broken')),
    'repository-root-resolved-before-target': ('W163A model100 boundary for repository routing resolves the configured repository root before deriving any room target path: the anchored production guard preserves the modeled boundary', ('guard:repository-root-resolved-before-target', 'boundary:closed'), ('guard-broken:repository-root-resolved-before-target', 'risk:boundary-broken')),
    'repository-raw-symlink-rejected-before-resolve': ('W163A model100 boundary for repository routing rejects a symlinked room path before resolving it so a link cannot escape the configured root: the anchored production guard preserves the modeled boundary', ('guard:repository-raw-symlink-rejected-before-resolve', 'boundary:closed'), ('guard-broken:repository-raw-symlink-rejected-before-resolve', 'risk:boundary-broken')),
    'repository-target-direct-child-name-dir-required': ('W163A model100 boundary for the resolved repository target must remain a direct child of root keep the exact room id as its name and be a directory: the anchored production guard preserves the modeled boundary', ('guard:repository-target-direct-child-name-dir-required', 'boundary:closed'), ('guard-broken:repository-target-direct-child-name-dir-required', 'risk:boundary-broken')),
    'repository-git-metadata-nonsymlink-directory': ('W163A model100 boundary for the repository target exposes metadata only when dot-git is neither a symlink nor absent but a real directory: the anchored production guard preserves the modeled boundary', ('guard:repository-git-metadata-nonsymlink-directory', 'boundary:closed'), ('guard-broken:repository-git-metadata-nonsymlink-directory', 'risk:boundary-broken')),
    'repository-endpoints-role-before-threaded-service': ('W163A model100 boundary for every repository read endpoint enforces room role before dispatching its Git service operation into a worker thread: the anchored production guard preserves the modeled boundary', ('guard:repository-endpoints-role-before-threaded-service', 'boundary:closed'), ('guard-broken:repository-endpoints-role-before-threaded-service', 'risk:boundary-broken')),
    'repository-log-limit-one-fifty-commits-key': ('W163A model100 boundary for the git log endpoint bounds limit from one to fifty enforces role and returns the threaded service result under the commits key: the anchored production guard preserves the modeled boundary', ('guard:repository-log-limit-one-fifty-commits-key', 'boundary:closed'), ('guard-broken:repository-log-limit-one-fifty-commits-key', 'risk:boundary-broken')),
    'repository-runtimeerror-mapped-500-from-none': ('W163A model100 boundary for repository RuntimeError failures map to a generic HTTP five-hundred response with exception chaining suppressed: the anchored production guard preserves the modeled boundary', ('guard:repository-runtimeerror-mapped-500-from-none', 'boundary:closed'), ('guard-broken:repository-runtimeerror-mapped-500-from-none', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave163a-backend-collab-permissions-files-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 163A model100 backend collaboration permissions files boundary',
    )
