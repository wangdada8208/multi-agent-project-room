"""Wave 168A model105 backend files knowledge repository and gateway boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 167A baseline 6,589 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave168a-backend-files-knowledge-repo-gateway-boundary'

CASE_ORDER = (
    'multipart-caps-parts-metadata-overhead-exact',
    'multipart-scan-budget-file-plus-overhead',
    'multipart-invalid-content-length-400',
    'multipart-declared-over-budget-413',
    'multipart-media-type-and-boundary-required',
    'multipart-parser-callbacks-exact-complete',
    'multipart-part-count-cap-enforced',
    'multipart-part-begin-resets-state',
    'multipart-content-disposition-case-insensitive-capture-clear',
    'multipart-missing-part-name-400',
    'multipart-nonfile-or-nameless-file-ignored',
    'multipart-duplicate-file-part-rejected',
    'multipart-file-state-marks-and-decodes-filename',
    'multipart-file-bytes-copied-into-pending',
    'multipart-nonfile-metadata-cap-413',
    'multipart-stream-skips-empty-and-enforces-scan-cap',
    'multipart-parser-errors-become-400',
    'multipart-sentinel-once-and-final-completeness',
    'files-read-roles-at-least-viewer',
    'files-room-storage-id-closed-grammar',
    'files-invalid-room-storage-path-400-before-path',
    'files-pagination-canonical-limit-and-offset',
    'files-encrypted-room-exact-transport-409',
    'files-role-policy-before-transport-gate',
    'files-read-exists-joins-current-user-permission',
    'files-read-exists-active-hub-role',
    'files-refresh-only-expired-or-incomplete-record',
    'files-recheck-member-update-lock-xmtp',
    'files-recheck-failure-unlinks-then-rethrows',
    'files-list-query-scoped-access-ordered-lookahead',
    'files-list-outerjoin-current-user-pagination-before-execute',
    'files-list-page-slice-hasmore-response-shape',
    'files-upload-auth-transport-safepath-before-parser',
    'files-upload-firstchunk-and-filename-errors',
    'files-upload-firstchunk-reyielded-before-rest',
    'files-filename-whitelist-leadingdot-utf8-cap',
    'files-stored-path-containment-before-temp-write',
    'files-write-cap-maps-413-and-recheck-after-write',
    'files-record-fields-commit-rollback-refresh-finalize-order',
    'files-download-query-exact-room-active-hub-role-file',
    'files-download-strict-path-no-symlink-fileresponse',
    'storage-upload-dir-size-prefix-token-exact',
    'storage-names-uuidhex-collision-resistant',
    'storage-temp-name-parser-strict-shape',
    'storage-directory-fsync-open-close-finally',
    'storage-write-exclusive-0600-empty-skip-cap-before-write',
    'storage-write-flush-fsync-cleanup-close-dirsync',
    'storage-finalize-replace-exact-size-fallback-dirsync',
    'storage-scan-direct-nonsymlink-classifies-temp',
    'knowledge-schema-title-content-author-bounds',
    'knowledge-title-clean-and-visible',
    'knowledge-content-clean-newline-explicit',
    'knowledge-create-member-transport-impersonation-order',
    'knowledge-create-author-always-current-user',
    'knowledge-list-canonical-role-transport-before-service',
    'knowledge-list-omits-content-response-shape',
    'knowledge-search-role-transport-before-clean-query',
    'knowledge-search-query-blank-or-unclean-422',
    'knowledge-get-role-transport-then-exact-404',
    'knowledge-service-create-author-exists-member-before-write',
    'knowledge-service-list-order-offset-lookahead-slice',
    'knowledge-service-exact-get-escaped-search-cap-projection',
    'repository-log-limit-canonical-before-role',
    'repository-symlink-rejected-before-resolve',
    'repository-direct-child-name-dir-required',
    'repository-git-metadata-nonsymlink-dir',
    'repository-routes-role-before-threaded-service',
    'git-time-output-list-field-constants-exact',
    'git-config-disables-repo-controlled-execution',
    'git-environment-fixed-argv-pipes-new-session',
    'git-log-nul-five-field-stride-capped-metadata',
    'gateway-invisible-or-whitespace-url-rejected',
    'gateway-url-scheme-host-required-errors-empty',
    'gateway-ipv6-bracketed-port-credentials-query-fragment-stripped',
    'gateway-health-readiness-details-safe-projection',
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
    'multipart-caps-parts-metadata-overhead-exact': ('W168A model105 backend files knowledge repository gateway boundary for multipart parsing caps parts at eight metadata at sixty-four KiB and scan overhead at one MiB: the anchored production guard preserves the modeled boundary', ('guard:multipart-caps-parts-metadata-overhead-exact', 'boundary:closed'), ('guard-broken:multipart-caps-parts-metadata-overhead-exact', 'risk:boundary-broken')),
    'multipart-scan-budget-file-plus-overhead': ('W168A model105 backend files knowledge repository gateway boundary for the multipart scan budget is exactly the configured file cap plus the multipart overhead allowance: the anchored production guard preserves the modeled boundary', ('guard:multipart-scan-budget-file-plus-overhead', 'boundary:closed'), ('guard-broken:multipart-scan-budget-file-plus-overhead', 'risk:boundary-broken')),
    'multipart-invalid-content-length-400': ('W168A model105 backend files knowledge repository gateway boundary for a noninteger multipart content length fails with a 400 before parsing: the anchored production guard preserves the modeled boundary', ('guard:multipart-invalid-content-length-400', 'boundary:closed'), ('guard-broken:multipart-invalid-content-length-400', 'risk:boundary-broken')),
    'multipart-declared-over-budget-413': ('W168A model105 backend files knowledge repository gateway boundary for a declared multipart body larger than the scan budget fails with 413 before parsing: the anchored production guard preserves the modeled boundary', ('guard:multipart-declared-over-budget-413', 'boundary:closed'), ('guard-broken:multipart-declared-over-budget-413', 'risk:boundary-broken')),
    'multipart-media-type-and-boundary-required': ('W168A model105 backend files knowledge repository gateway boundary for multipart parsing requires multipart/form-data and a boundary or returns 422 before any upload state: the anchored production guard preserves the modeled boundary', ('guard:multipart-media-type-and-boundary-required', 'boundary:closed'), ('guard-broken:multipart-media-type-and-boundary-required', 'risk:boundary-broken')),
    'multipart-parser-callbacks-exact-complete': ('W168A model105 backend files knowledge repository gateway boundary for the streaming parser registers the exact part data header and end callbacks needed for bounded parsing: the anchored production guard preserves the modeled boundary', ('guard:multipart-parser-callbacks-exact-complete', 'boundary:closed'), ('guard-broken:multipart-parser-callbacks-exact-complete', 'risk:boundary-broken')),
    'multipart-part-count-cap-enforced': ('W168A model105 backend files knowledge repository gateway boundary for every multipart part increments the count and the ninth part is rejected with 400: the anchored production guard preserves the modeled boundary', ('guard:multipart-part-count-cap-enforced', 'boundary:closed'), ('guard-broken:multipart-part-count-cap-enforced', 'risk:boundary-broken')),
    'multipart-part-begin-resets-state': ('W168A model105 backend files knowledge repository gateway boundary for each new multipart part clears disposition partial headers and in-file state before bytes arrive: the anchored production guard preserves the modeled boundary', ('guard:multipart-part-begin-resets-state', 'boundary:closed'), ('guard-broken:multipart-part-begin-resets-state', 'risk:boundary-broken')),
    'multipart-content-disposition-case-insensitive-capture-clear': ('W168A model105 backend files knowledge repository gateway boundary for only a case-insensitive content-disposition header is retained and partial header buffers are cleared after every header: the anchored production guard preserves the modeled boundary', ('guard:multipart-content-disposition-case-insensitive-capture-clear', 'boundary:closed'), ('guard-broken:multipart-content-disposition-case-insensitive-capture-clear', 'risk:boundary-broken')),
    'multipart-missing-part-name-400': ('W168A model105 backend files knowledge repository gateway boundary for a multipart part without a name is rejected with 400 before any file byte is emitted: the anchored production guard preserves the modeled boundary', ('guard:multipart-missing-part-name-400', 'boundary:closed'), ('guard-broken:multipart-missing-part-name-400', 'risk:boundary-broken')),
    'multipart-nonfile-or-nameless-file-ignored': ('W168A model105 backend files knowledge repository gateway boundary for parts other than the single file field or without a filename return before file state is enabled: the anchored production guard preserves the modeled boundary', ('guard:multipart-nonfile-or-nameless-file-ignored', 'boundary:closed'), ('guard-broken:multipart-nonfile-or-nameless-file-ignored', 'risk:boundary-broken')),
    'multipart-duplicate-file-part-rejected': ('W168A model105 backend files knowledge repository gateway boundary for a second file part is rejected instead of concatenating or replacing the first upload: the anchored production guard preserves the modeled boundary', ('guard:multipart-duplicate-file-part-rejected', 'boundary:closed'), ('guard-broken:multipart-duplicate-file-part-rejected', 'risk:boundary-broken')),
    'multipart-file-state-marks-and-decodes-filename': ('W168A model105 backend files knowledge repository gateway boundary for the first valid file part marks file state and decodes its filename without emitting bytes early: the anchored production guard preserves the modeled boundary', ('guard:multipart-file-state-marks-and-decodes-filename', 'boundary:closed'), ('guard-broken:multipart-file-state-marks-and-decodes-filename', 'risk:boundary-broken')),
    'multipart-file-bytes-copied-into-pending': ('W168A model105 backend files knowledge repository gateway boundary for file-part bytes are copied into the pending queue and do not share mutable parser buffers: the anchored production guard preserves the modeled boundary', ('guard:multipart-file-bytes-copied-into-pending', 'boundary:closed'), ('guard-broken:multipart-file-bytes-copied-into-pending', 'risk:boundary-broken')),
    'multipart-nonfile-metadata-cap-413': ('W168A model105 backend files knowledge repository gateway boundary for non-file multipart part body bytes accumulate across parts and fail with 413 after sixty-four KiB: the anchored production guard preserves the modeled boundary', ('guard:multipart-nonfile-metadata-cap-413', 'boundary:closed'), ('guard-broken:multipart-nonfile-metadata-cap-413', 'risk:boundary-broken')),
    'multipart-stream-skips-empty-and-enforces-scan-cap': ('W168A model105 backend files knowledge repository gateway boundary for empty network chunks are skipped while every nonempty chunk counts toward the total scan cap: the anchored production guard preserves the modeled boundary', ('guard:multipart-stream-skips-empty-and-enforces-scan-cap', 'boundary:closed'), ('guard-broken:multipart-stream-skips-empty-and-enforces-scan-cap', 'risk:boundary-broken')),
    'multipart-parser-errors-become-400': ('W168A model105 backend files knowledge repository gateway boundary for multipart parser write and finalize errors become stable 400 invalid-multipart responses: the anchored production guard preserves the modeled boundary', ('guard:multipart-parser-errors-become-400', 'boundary:closed'), ('guard-broken:multipart-parser-errors-become-400', 'risk:boundary-broken')),
    'multipart-sentinel-once-and-final-completeness': ('W168A model105 backend files knowledge repository gateway boundary for the filename-ready zero-byte sentinel is emitted once while missing or incomplete multipart data is rejected at finalization: the anchored production guard preserves the modeled boundary', ('guard:multipart-sentinel-once-and-final-completeness', 'boundary:closed'), ('guard-broken:multipart-sentinel-once-and-final-completeness', 'risk:boundary-broken')),
    'files-read-roles-at-least-viewer': ('W168A model105 backend files knowledge repository gateway boundary for file read access uses the shared role lattice at viewer or higher: the anchored production guard preserves the modeled boundary', ('guard:files-read-roles-at-least-viewer', 'boundary:closed'), ('guard-broken:files-read-roles-at-least-viewer', 'risk:boundary-broken')),
    'files-room-storage-id-closed-grammar': ('W168A model105 backend files knowledge repository gateway boundary for room storage identifiers must be one alphanumeric character followed by at most thirty-five alphanumeric dot underscore or hyphen characters: the anchored production guard preserves the modeled boundary', ('guard:files-room-storage-id-closed-grammar', 'boundary:closed'), ('guard-broken:files-room-storage-id-closed-grammar', 'risk:boundary-broken')),
    'files-invalid-room-storage-path-400-before-path': ('W168A model105 backend files knowledge repository gateway boundary for an invalid room storage id raises 400 before any upload path is constructed: the anchored production guard preserves the modeled boundary', ('guard:files-invalid-room-storage-path-400-before-path', 'boundary:closed'), ('guard-broken:files-invalid-room-storage-path-400-before-path', 'risk:boundary-broken')),
    'files-pagination-canonical-limit-and-offset': ('W168A model105 backend files knowledge repository gateway boundary for file pagination rejects noncanonical limit or offset query values before database execution: the anchored production guard preserves the modeled boundary', ('guard:files-pagination-canonical-limit-and-offset', 'boundary:closed'), ('guard-broken:files-pagination-canonical-limit-and-offset', 'risk:boundary-broken')),
    'files-encrypted-room-exact-transport-409': ('W168A model105 backend files knowledge repository gateway boundary for the file encrypted-room guard loads the exact room and rejects only XMTP transport with body_not_on_hub: the anchored production guard preserves the modeled boundary', ('guard:files-encrypted-room-exact-transport-409', 'boundary:closed'), ('guard-broken:files-encrypted-room-exact-transport-409', 'risk:boundary-broken')),
    'files-role-policy-before-transport-gate': ('W168A model105 backend files knowledge repository gateway boundary for file access applies room role and active policy before the XMTP transport gate: the anchored production guard preserves the modeled boundary', ('guard:files-role-policy-before-transport-gate', 'boundary:closed'), ('guard-broken:files-role-policy-before-transport-gate', 'risk:boundary-broken')),
    'files-read-exists-joins-current-user-permission': ('W168A model105 backend files knowledge repository gateway boundary for file list visibility requires a joined permission row for the exact current user: the anchored production guard preserves the modeled boundary', ('guard:files-read-exists-joins-current-user-permission', 'boundary:closed'), ('guard-broken:files-read-exists-joins-current-user-permission', 'risk:boundary-broken')),
    'files-read-exists-active-hub-role': ('W168A model105 backend files knowledge repository gateway boundary for file list visibility filters to active non-XMTP rooms with an allowed hub read role: the anchored production guard preserves the modeled boundary', ('guard:files-read-exists-active-hub-role', 'boundary:closed'), ('guard-broken:files-read-exists-active-hub-role', 'risk:boundary-broken')),
    'files-refresh-only-expired-or-incomplete-record': ('W168A model105 backend files knowledge repository gateway boundary for uploaded file rows are refreshed only when expired or missing database id or upload timestamp: the anchored production guard preserves the modeled boundary', ('guard:files-refresh-only-expired-or-incomplete-record', 'boundary:closed'), ('guard-broken:files-refresh-only-expired-or-incomplete-record', 'risk:boundary-broken')),
    'files-recheck-member-update-lock-xmtp': ('W168A model105 backend files knowledge repository gateway boundary for upload membership recheck uses the shared member role update helper write-locked on PostgreSQL and rejects XMTP transport: the anchored production guard preserves the modeled boundary', ('guard:files-recheck-member-update-lock-xmtp', 'boundary:closed'), ('guard-broken:files-recheck-member-update-lock-xmtp', 'risk:boundary-broken')),
    'files-recheck-failure-unlinks-then-rethrows': ('W168A model105 backend files knowledge repository gateway boundary for any upload membership recheck failure deletes the temporary file before the error escapes: the anchored production guard preserves the modeled boundary', ('guard:files-recheck-failure-unlinks-then-rethrows', 'boundary:closed'), ('guard-broken:files-recheck-failure-unlinks-then-rethrows', 'risk:boundary-broken')),
    'files-list-query-scoped-access-ordered-lookahead': ('W168A model105 backend files knowledge repository gateway boundary for file listing scopes rows to the room and access exists subquery then orders deterministically with limit plus one lookahead: the anchored production guard preserves the modeled boundary', ('guard:files-list-query-scoped-access-ordered-lookahead', 'boundary:closed'), ('guard-broken:files-list-query-scoped-access-ordered-lookahead', 'risk:boundary-broken')),
    'files-list-outerjoin-current-user-pagination-before-execute': ('W168A model105 backend files knowledge repository gateway boundary for file listing outer joins the current user permission and validates canonical pagination before executing the query: the anchored production guard preserves the modeled boundary', ('guard:files-list-outerjoin-current-user-pagination-before-execute', 'boundary:closed'), ('guard-broken:files-list-outerjoin-current-user-pagination-before-execute', 'risk:boundary-broken')),
    'files-list-page-slice-hasmore-response-shape': ('W168A model105 backend files knowledge repository gateway boundary for file list responses trim the lookahead row compute has_more and return only files limit offset and has_more: the anchored production guard preserves the modeled boundary', ('guard:files-list-page-slice-hasmore-response-shape', 'boundary:closed'), ('guard-broken:files-list-page-slice-hasmore-response-shape', 'risk:boundary-broken')),
    'files-upload-auth-transport-safepath-before-parser': ('W168A model105 backend files knowledge repository gateway boundary for file upload requires member access then rejects encrypted rooms and validates the storage path before multipart parsing: the anchored production guard preserves the modeled boundary', ('guard:files-upload-auth-transport-safepath-before-parser', 'boundary:closed'), ('guard-broken:files-upload-auth-transport-safepath-before-parser', 'risk:boundary-broken')),
    'files-upload-firstchunk-and-filename-errors': ('W168A model105 backend files knowledge repository gateway boundary for file upload maps no network file to 422 no filename part to 422 and an empty filename to 400: the anchored production guard preserves the modeled boundary', ('guard:files-upload-firstchunk-and-filename-errors', 'boundary:closed'), ('guard-broken:files-upload-firstchunk-and-filename-errors', 'risk:boundary-broken')),
    'files-upload-firstchunk-reyielded-before-rest': ('W168A model105 backend files knowledge repository gateway boundary for the first emitted multipart sentinel is reyielded ahead of all remaining network chunks exactly once: the anchored production guard preserves the modeled boundary', ('guard:files-upload-firstchunk-reyielded-before-rest', 'boundary:closed'), ('guard-broken:files-upload-firstchunk-reyielded-before-rest', 'risk:boundary-broken')),
    'files-filename-whitelist-leadingdot-utf8-cap': ('W168A model105 backend files knowledge repository gateway boundary for uploaded filenames use a closed character whitelist reject leading dots and cap UTF-8 bytes at 128: the anchored production guard preserves the modeled boundary', ('guard:files-filename-whitelist-leadingdot-utf8-cap', 'boundary:closed'), ('guard-broken:files-filename-whitelist-leadingdot-utf8-cap', 'risk:boundary-broken')),
    'files-stored-path-containment-before-temp-write': ('W168A model105 backend files knowledge repository gateway boundary for the final stored path undergoes a resolved-path prefix check before any temporary write begins: the anchored production guard preserves the modeled boundary', ('guard:files-stored-path-containment-before-temp-write', 'boundary:closed'), ('guard-broken:files-stored-path-containment-before-temp-write', 'risk:boundary-broken')),
    'files-write-cap-maps-413-and-recheck-after-write': ('W168A model105 backend files knowledge repository gateway boundary for oversize temporary writes map to 413 and membership is rechecked only after the complete temporary write: the anchored production guard preserves the modeled boundary', ('guard:files-write-cap-maps-413-and-recheck-after-write', 'boundary:closed'), ('guard-broken:files-write-cap-maps-413-and-recheck-after-write', 'risk:boundary-broken')),
    'files-record-fields-commit-rollback-refresh-finalize-order': ('W168A model105 backend files knowledge repository gateway boundary for file metadata records exact room clean filename stored name size and uploader then commit uses rollback cleanup on failure conditional refresh and finalize after commit: the anchored production guard preserves the modeled boundary', ('guard:files-record-fields-commit-rollback-refresh-finalize-order', 'boundary:closed'), ('guard-broken:files-record-fields-commit-rollback-refresh-finalize-order', 'risk:boundary-broken')),
    'files-download-query-exact-room-active-hub-role-file': ('W168A model105 backend files knowledge repository gateway boundary for file download joins exact room permission and file constraints for active non-XMTP rooms and allowed roles: the anchored production guard preserves the modeled boundary', ('guard:files-download-query-exact-room-active-hub-role-file', 'boundary:closed'), ('guard-broken:files-download-query-exact-room-active-hub-role-file', 'risk:boundary-broken')),
    'files-download-strict-path-no-symlink-fileresponse': ('W168A model105 backend files knowledge repository gateway boundary for file download requires strict in-room resolution rejects symlink or nonregular paths and returns the resolved file with the persisted display filename: the anchored production guard preserves the modeled boundary', ('guard:files-download-strict-path-no-symlink-fileresponse', 'boundary:closed'), ('guard-broken:files-download-strict-path-no-symlink-fileresponse', 'risk:boundary-broken')),
    'storage-upload-dir-size-prefix-token-exact': ('W168A model105 backend files knowledge repository gateway boundary for upload storage uses the repository uploads directory a fifty MiB cap hidden temp prefix and a thirty-two hex token: the anchored production guard preserves the modeled boundary', ('guard:storage-upload-dir-size-prefix-token-exact', 'boundary:closed'), ('guard-broken:storage-upload-dir-size-prefix-token-exact', 'risk:boundary-broken')),
    'storage-names-uuidhex-collision-resistant': ('W168A model105 backend files knowledge repository gateway boundary for stored and temporary upload names both include fresh UUID hexadecimal material before user-controlled suffixes: the anchored production guard preserves the modeled boundary', ('guard:storage-names-uuidhex-collision-resistant', 'boundary:closed'), ('guard-broken:storage-names-uuidhex-collision-resistant', 'risk:boundary-broken')),
    'storage-temp-name-parser-strict-shape': ('W168A model105 backend files knowledge repository gateway boundary for temporary upload names must have the prefix a thirty-two lowercase hex token a dash and a nonempty suffix: the anchored production guard preserves the modeled boundary', ('guard:storage-temp-name-parser-strict-shape', 'boundary:closed'), ('guard-broken:storage-temp-name-parser-strict-shape', 'risk:boundary-broken')),
    'storage-directory-fsync-open-close-finally': ('W168A model105 backend files knowledge repository gateway boundary for directory fsync opens a read-only directory descriptor and closes it in finally: the anchored production guard preserves the modeled boundary', ('guard:storage-directory-fsync-open-close-finally', 'boundary:closed'), ('guard-broken:storage-directory-fsync-open-close-finally', 'risk:boundary-broken')),
    'storage-write-exclusive-0600-empty-skip-cap-before-write': ('W168A model105 backend files knowledge repository gateway boundary for temporary upload writes use exclusive 0600 creation skip empty chunks and enforce the byte cap before writing a chunk: the anchored production guard preserves the modeled boundary', ('guard:storage-write-exclusive-0600-empty-skip-cap-before-write', 'boundary:closed'), ('guard-broken:storage-write-exclusive-0600-empty-skip-cap-before-write', 'risk:boundary-broken')),
    'storage-write-flush-fsync-cleanup-close-dirsync': ('W168A model105 backend files knowledge repository gateway boundary for temporary upload success flushes and fsyncs file data while failure closes and unlinks and success then closes and directory-fsyncs: the anchored production guard preserves the modeled boundary', ('guard:storage-write-flush-fsync-cleanup-close-dirsync', 'boundary:closed'), ('guard-broken:storage-write-flush-fsync-cleanup-close-dirsync', 'risk:boundary-broken')),
    'storage-finalize-replace-exact-size-fallback-dirsync': ('W168A model105 backend files knowledge repository gateway boundary for upload finalization atomically replaces the temporary file accepts only an exact-size existing final file after a race and fsyncs the parent directory: the anchored production guard preserves the modeled boundary', ('guard:storage-finalize-replace-exact-size-fallback-dirsync', 'boundary:closed'), ('guard-broken:storage-finalize-replace-exact-size-fallback-dirsync', 'risk:boundary-broken')),
    'storage-scan-direct-nonsymlink-classifies-temp': ('W168A model105 backend files knowledge repository gateway boundary for upload scanning visits only direct nonsymlink room directories and files then classifies strict temporary names separately from regular files: the anchored production guard preserves the modeled boundary', ('guard:storage-scan-direct-nonsymlink-classifies-temp', 'boundary:closed'), ('guard-broken:storage-scan-direct-nonsymlink-classifies-temp', 'risk:boundary-broken')),
    'knowledge-schema-title-content-author-bounds': ('W168A model105 backend files knowledge repository gateway boundary for knowledge creation schema bounds title content and optional author id lengths at the request boundary: the anchored production guard preserves the modeled boundary', ('guard:knowledge-schema-title-content-author-bounds', 'boundary:closed'), ('guard-broken:knowledge-schema-title-content-author-bounds', 'risk:boundary-broken')),
    'knowledge-title-clean-and-visible': ('W168A model105 backend files knowledge repository gateway boundary for knowledge titles must pass metadata control validation and normalize to visible text: the anchored production guard preserves the modeled boundary', ('guard:knowledge-title-clean-and-visible', 'boundary:closed'), ('guard-broken:knowledge-title-clean-and-visible', 'risk:boundary-broken')),
    'knowledge-content-clean-newline-explicit': ('W168A model105 backend files knowledge repository gateway boundary for knowledge content validation uses the shared metadata control validator with multiline whitespace explicitly enabled: the anchored production guard preserves the modeled boundary', ('guard:knowledge-content-clean-newline-explicit', 'boundary:closed'), ('guard-broken:knowledge-content-clean-newline-explicit', 'risk:boundary-broken')),
    'knowledge-create-member-transport-impersonation-order': ('W168A model105 backend files knowledge repository gateway boundary for knowledge creation checks member role then encrypted transport then author impersonation before service write: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-member-transport-impersonation-order', 'boundary:closed'), ('guard-broken:knowledge-create-member-transport-impersonation-order', 'risk:boundary-broken')),
    'knowledge-create-author-always-current-user': ('W168A model105 backend files knowledge repository gateway boundary for knowledge creation always persists the authenticated user id as author regardless of the request author field: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-author-always-current-user', 'boundary:closed'), ('guard-broken:knowledge-create-author-always-current-user', 'risk:boundary-broken')),
    'knowledge-list-canonical-role-transport-before-service': ('W168A model105 backend files knowledge repository gateway boundary for knowledge list validates canonical pagination then role then encrypted transport before calling the service: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-canonical-role-transport-before-service', 'boundary:closed'), ('guard-broken:knowledge-list-canonical-role-transport-before-service', 'risk:boundary-broken')),
    'knowledge-list-omits-content-response-shape': ('W168A model105 backend files knowledge repository gateway boundary for knowledge list projects documents without content and returns exact limit offset and has_more metadata: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-omits-content-response-shape', 'boundary:closed'), ('guard-broken:knowledge-list-omits-content-response-shape', 'risk:boundary-broken')),
    'knowledge-search-role-transport-before-clean-query': ('W168A model105 backend files knowledge repository gateway boundary for knowledge search checks role and encrypted transport before rejecting blank or control-bearing query text: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-role-transport-before-clean-query', 'boundary:closed'), ('guard-broken:knowledge-search-role-transport-before-clean-query', 'risk:boundary-broken')),
    'knowledge-search-query-blank-or-unclean-422': ('W168A model105 backend files knowledge repository gateway boundary for blank or metadata-unclean document searches fail with stable 422 before database search: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-query-blank-or-unclean-422', 'boundary:closed'), ('guard-broken:knowledge-search-query-blank-or-unclean-422', 'risk:boundary-broken')),
    'knowledge-get-role-transport-then-exact-404': ('W168A model105 backend files knowledge repository gateway boundary for knowledge document reads check role and encrypted transport before returning a stable 404 for a missing exact document: the anchored production guard preserves the modeled boundary', ('guard:knowledge-get-role-transport-then-exact-404', 'boundary:closed'), ('guard-broken:knowledge-get-role-transport-then-exact-404', 'risk:boundary-broken')),
    'knowledge-service-create-author-exists-member-before-write': ('W168A model105 backend files knowledge repository gateway boundary for the knowledge service requires an existing author and the shared member permission update helper write-locked on PostgreSQL before adding the document row: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-create-author-exists-member-before-write', 'boundary:closed'), ('guard-broken:knowledge-service-create-author-exists-member-before-write', 'risk:boundary-broken')),
    'knowledge-service-list-order-offset-lookahead-slice': ('W168A model105 backend files knowledge repository gateway boundary for knowledge service listing orders by update time and id then uses offset plus one lookahead before slicing and reporting has_more: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-list-order-offset-lookahead-slice', 'boundary:closed'), ('guard-broken:knowledge-service-list-order-offset-lookahead-slice', 'risk:boundary-broken')),
    'knowledge-service-exact-get-escaped-search-cap-projection': ('W168A model105 backend files knowledge repository gateway boundary for knowledge service reads exact room documents and escapes search wildcards with a twenty-row cap then emits id title snippet and update time without a full content field: the anchored production guard preserves the modeled boundary', ('guard:knowledge-service-exact-get-escaped-search-cap-projection', 'boundary:closed'), ('guard-broken:knowledge-service-exact-get-escaped-search-cap-projection', 'risk:boundary-broken')),
    'repository-log-limit-canonical-before-role': ('W168A model105 backend files knowledge repository gateway boundary for repository log rejects noncanonical limit input before role checking or git work: the anchored production guard preserves the modeled boundary', ('guard:repository-log-limit-canonical-before-role', 'boundary:closed'), ('guard-broken:repository-log-limit-canonical-before-role', 'risk:boundary-broken')),
    'repository-symlink-rejected-before-resolve': ('W168A model105 backend files knowledge repository gateway boundary for a symlinked room repository path is rejected before target resolution: the anchored production guard preserves the modeled boundary', ('guard:repository-symlink-rejected-before-resolve', 'boundary:closed'), ('guard-broken:repository-symlink-rejected-before-resolve', 'risk:boundary-broken')),
    'repository-direct-child-name-dir-required': ('W168A model105 backend files knowledge repository gateway boundary for a repository must resolve to a direct child of root whose exact name is the room id and whose target is a directory: the anchored production guard preserves the modeled boundary', ('guard:repository-direct-child-name-dir-required', 'boundary:closed'), ('guard-broken:repository-direct-child-name-dir-required', 'risk:boundary-broken')),
    'repository-git-metadata-nonsymlink-dir': ('W168A model105 backend files knowledge repository gateway boundary for repository access requires a nonsymlink .git directory before constructing the git service: the anchored production guard preserves the modeled boundary', ('guard:repository-git-metadata-nonsymlink-dir', 'boundary:closed'), ('guard-broken:repository-git-metadata-nonsymlink-dir', 'risk:boundary-broken')),
    'repository-routes-role-before-threaded-service': ('W168A model105 backend files knowledge repository gateway boundary for every repository read route checks room role before threading the read-only git service: the anchored production guard preserves the modeled boundary', ('guard:repository-routes-role-before-threaded-service', 'boundary:closed'), ('guard-broken:repository-routes-role-before-threaded-service', 'risk:boundary-broken')),
    'git-time-output-list-field-constants-exact': ('W168A model105 backend files knowledge repository gateway boundary for git queries bound lifetime output stderr list entries and metadata field lengths with exact constants: the anchored production guard preserves the modeled boundary', ('guard:git-time-output-list-field-constants-exact', 'boundary:closed'), ('guard-broken:git-time-output-list-field-constants-exact', 'risk:boundary-broken')),
    'git-config-disables-repo-controlled-execution': ('W168A model105 backend files knowledge repository gateway boundary for git invocation disables filesystem monitors untracked-cache external diff pagers and signature display through fixed command-line config: the anchored production guard preserves the modeled boundary', ('guard:git-config-disables-repo-controlled-execution', 'boundary:closed'), ('guard-broken:git-config-disables-repo-controlled-execution', 'risk:boundary-broken')),
    'git-environment-fixed-argv-pipes-new-session': ('W168A model105 backend files knowledge repository gateway boundary for git execution disables prompts plus system and global config then uses fixed argv pipes and a new session: the anchored production guard preserves the modeled boundary', ('guard:git-environment-fixed-argv-pipes-new-session', 'boundary:closed'), ('guard-broken:git-environment-fixed-argv-pipes-new-session', 'risk:boundary-broken')),
    'git-log-nul-five-field-stride-capped-metadata': ('W168A model105 backend files knowledge repository gateway boundary for git log parsing requires five NUL-separated fields plus terminator per commit and caps author email and subject metadata: the anchored production guard preserves the modeled boundary', ('guard:git-log-nul-five-field-stride-capped-metadata', 'boundary:closed'), ('guard-broken:git-log-nul-five-field-stride-capped-metadata', 'risk:boundary-broken')),
    'gateway-invisible-or-whitespace-url-rejected': ('W168A model105 backend files knowledge repository gateway boundary for gateway public URL metadata rejects characters without visible ink before URL parsing: the anchored production guard preserves the modeled boundary', ('guard:gateway-invisible-or-whitespace-url-rejected', 'boundary:closed'), ('guard-broken:gateway-invisible-or-whitespace-url-rejected', 'risk:boundary-broken')),
    'gateway-url-scheme-host-required-errors-empty': ('W168A model105 backend files knowledge repository gateway boundary for gateway public URLs allow only HTTP or HTTPS with a hostname and collapse type or port errors to empty metadata: the anchored production guard preserves the modeled boundary', ('guard:gateway-url-scheme-host-required-errors-empty', 'boundary:closed'), ('guard-broken:gateway-url-scheme-host-required-errors-empty', 'risk:boundary-broken')),
    'gateway-ipv6-bracketed-port-credentials-query-fragment-stripped': ('W168A model105 backend files knowledge repository gateway boundary for gateway public URLs bracket IPv6 hosts preserve ports and strip credentials query and fragment material: the anchored production guard preserves the modeled boundary', ('guard:gateway-ipv6-bracketed-port-credentials-query-fragment-stripped', 'boundary:closed'), ('guard-broken:gateway-ipv6-bracketed-port-credentials-query-fragment-stripped', 'risk:boundary-broken')),
    'gateway-health-readiness-details-safe-projection': ('W168A model105 backend files knowledge repository gateway boundary for gateway health is static readiness returns exact 200 or 503 shapes and details expose a sanitized public URL with bounded service and database metadata: the anchored production guard preserves the modeled boundary', ('guard:gateway-health-readiness-details-safe-projection', 'boundary:closed'), ('guard-broken:gateway-health-readiness-details-safe-projection', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave168a-backend-files-knowledge-repo-gateway-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 168A model105 backend files knowledge repository gateway boundary',
    )
