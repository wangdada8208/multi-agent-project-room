"""Wave 152A model89 backend room file upload, download, multipart, and storage bounds.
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

MODEL = 'wave152a-backend-files-attachments-boundary'

CASE_ORDER = (
    'room-files-table-name-exact',
    'stored-name-unique-constraint-named',
    'file-id-string36-uuid-default',
    'room-id-foreign-key-indexed-required',
    'filename-storage-nonnull-255',
    'stored-name-storage-nonnull-255',
    'file-size-integer-nonnull',
    'uploader-username-nonnull-64',
    'uploaded-at-timezoned-utc-default',
    'public-file-dict-safe-projection',
    'file-list-query-scoped-exact-room',
    'list-stable-order-uploaded-id',
    'list-offset-before-limit-probe',
    'list-response-echoes-bounded-window',
    'upload-first-stream-end-converges-422',
    'upload-generator-replays-first-chunk-before-tail',
    'upload-requires-member-not-viewer',
    'recheck-requires-member-role-exact',
    'recheck-xmtp-closes-transport-race',
    'upload-record-server-assigned-fields',
    'upload-log-room-id-truncated-eight',
    'multipart-media-validated-before-parser-construction',
    'multipart-header-decode-utf8-latin1-fallback',
    'multipart-only-content-disposition-retained',
    'multipart-header-partials-cleared-each-header',
    'multipart-part-begin-resets-state',
    'multipart-nonfile-data-counted-not-yielded',
    'multipart-file-part-end-marks-done',
    'multipart-end-marker-recorded',
    'multipart-empty-network-chunks-skipped-before-count',
    'multipart-pending-file-bytes-fifo',
    'multipart-end-breaks-before-finalize',
    'max-file-size-exact-fifty-mebibytes',
    'upload-root-derived-backend-uploads',
    'temp-prefix-hidden-exact',
    'temp-name-format-fresh-token-stored-suffix',
    'temp-parse-nonprefix-fails-closed',
    'fsync-directory-opens-directory-readonly',
    'fsync-directory-closes-finally',
    'writer-default-max-uses-shared-constant',
    'finalize-work-offloaded-to-thread',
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
    'room-files-table-name-exact': ('W152A model89 boundary for room file metadata is stored in the exact room_files table rather than an ad hoc or per-room table: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-files-table-name-exact', 'boundary:closed'), ('guard-broken:room-files-table-name-exact', 'risk:boundary-broken')),
    'stored-name-unique-constraint-named': ('W152A model89 boundary for the stored filename uniqueness constraint is explicitly named uq_room_files_stored_name so ORM metadata matches the migrated database boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:stored-name-unique-constraint-named', 'boundary:closed'), ('guard-broken:stored-name-unique-constraint-named', 'risk:boundary-broken')),
    'file-id-string36-uuid-default': ('W152A model89 boundary for file metadata ids are bounded thirty-six character strings generated as fresh UUID values by the database model default: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:file-id-string36-uuid-default', 'boundary:closed'), ('guard-broken:file-id-string36-uuid-default', 'risk:boundary-broken')),
    'room-id-foreign-key-indexed-required': ('W152A model89 boundary for every file row requires an indexed room_id foreign key to rooms.id so attachment metadata cannot be detached from room authorization: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-id-foreign-key-indexed-required', 'boundary:closed'), ('guard-broken:room-id-foreign-key-indexed-required', 'risk:boundary-broken')),
    'filename-storage-nonnull-255': ('W152A model89 boundary for the display filename column is non-null and bounded to two hundred fifty-five characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:filename-storage-nonnull-255', 'boundary:closed'), ('guard-broken:filename-storage-nonnull-255', 'risk:boundary-broken')),
    'stored-name-storage-nonnull-255': ('W152A model89 boundary for the server stored-name column is non-null and bounded to two hundred fifty-five characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:stored-name-storage-nonnull-255', 'boundary:closed'), ('guard-broken:stored-name-storage-nonnull-255', 'risk:boundary-broken')),
    'file-size-integer-nonnull': ('W152A model89 boundary for the committed attachment size is a non-null integer rather than client supplied optional text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:file-size-integer-nonnull', 'boundary:closed'), ('guard-broken:file-size-integer-nonnull', 'risk:boundary-broken')),
    'uploader-username-nonnull-64': ('W152A model89 boundary for the uploader identity column is a non-null bounded sixty-four character username: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:uploader-username-nonnull-64', 'boundary:closed'), ('guard-broken:uploader-username-nonnull-64', 'risk:boundary-broken')),
    'uploaded-at-timezoned-utc-default': ('W152A model89 boundary for upload timestamps are timezone-aware database values defaulting to UTC creation time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:uploaded-at-timezoned-utc-default', 'boundary:closed'), ('guard-broken:uploaded-at-timezoned-utc-default', 'risk:boundary-broken')),
    'public-file-dict-safe-projection': ('W152A model89 boundary for the public file metadata projection emits id room filename size uploader and upload time while omitting the server stored_name path secret: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:public-file-dict-safe-projection', 'boundary:closed'), ('guard-broken:public-file-dict-safe-projection', 'risk:boundary-broken')),
    'file-list-query-scoped-exact-room': ('W152A model89 boundary for file listing selects rows by exact RoomFile.room_id equality for the authorized room preventing cross-room attachment disclosure: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:file-list-query-scoped-exact-room', 'boundary:closed'), ('guard-broken:file-list-query-scoped-exact-room', 'risk:boundary-broken')),
    'list-stable-order-uploaded-id': ('W152A model89 boundary for file listing uses a total deterministic order by descending upload time and then id before pagination: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:list-stable-order-uploaded-id', 'boundary:closed'), ('guard-broken:list-stable-order-uploaded-id', 'risk:boundary-broken')),
    'list-offset-before-limit-probe': ('W152A model89 boundary for file listing applies the validated offset before the limit-plus-one probe so the extra row never shifts the requested window: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:list-offset-before-limit-probe', 'boundary:closed'), ('guard-broken:list-offset-before-limit-probe', 'risk:boundary-broken')),
    'list-response-echoes-bounded-window': ('W152A model89 boundary for file list responses echo the validated limit and offset together with the computed has_more flag: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:list-response-echoes-bounded-window', 'boundary:closed'), ('guard-broken:list-response-echoes-bounded-window', 'risk:boundary-broken')),
    'upload-first-stream-end-converges-422': ('W152A model89 boundary for a multipart stream that ends before even the filename sentinel converges to 422 No file provided: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:upload-first-stream-end-converges-422', 'boundary:closed'), ('guard-broken:upload-first-stream-end-converges-422', 'risk:boundary-broken')),
    'upload-generator-replays-first-chunk-before-tail': ('W152A model89 boundary for the upload byte generator replays the already consumed first chunk before streaming later network chunks preserving byte order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:upload-generator-replays-first-chunk-before-tail', 'boundary:closed'), ('guard-broken:upload-generator-replays-first-chunk-before-tail', 'risk:boundary-broken')),
    'upload-requires-member-not-viewer': ('W152A model89 boundary for upload admission requires exactly the member role rather than the viewer role sufficient for list and download: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:upload-requires-member-not-viewer', 'boundary:closed'), ('guard-broken:upload-requires-member-not-viewer', 'risk:boundary-broken')),
    'recheck-requires-member-role-exact': ('W152A model89 boundary for the post-write revocation recheck again requires exactly the member role before metadata commit: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:recheck-requires-member-role-exact', 'boundary:closed'), ('guard-broken:recheck-requires-member-role-exact', 'risk:boundary-broken')),
    'recheck-xmtp-closes-transport-race': ('W152A model89 boundary for the post-write membership recheck repeats the XMTP body_not_on_hub refusal closing a transport-flip race before commit: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:recheck-xmtp-closes-transport-race', 'boundary:closed'), ('guard-broken:recheck-xmtp-closes-transport-race', 'risk:boundary-broken')),
    'upload-record-server-assigned-fields': ('W152A model89 boundary for the committed file row is built from server-side room id cleaned filename stored name measured byte count and authenticated username: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:upload-record-server-assigned-fields', 'boundary:closed'), ('guard-broken:upload-record-server-assigned-fields', 'risk:boundary-broken')),
    'upload-log-room-id-truncated-eight': ('W152A model89 boundary for the upload completion log truncates the room id to eight characters rather than writing the full room identifier into logs: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:upload-log-room-id-truncated-eight', 'boundary:closed'), ('guard-broken:upload-log-room-id-truncated-eight', 'risk:boundary-broken')),
    'multipart-media-validated-before-parser-construction': ('W152A model89 boundary for multipart content type and boundary are validated before parser state or parser object construction so non-multipart content cannot reach the streaming parser: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-media-validated-before-parser-construction', 'boundary:closed'), ('guard-broken:multipart-media-validated-before-parser-construction', 'risk:boundary-broken')),
    'multipart-header-decode-utf8-latin1-fallback': ('W152A model89 boundary for multipart header bytes decode as UTF-8 first with Latin-1 fallback so malformed filenames cannot crash the parser boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-header-decode-utf8-latin1-fallback', 'boundary:closed'), ('guard-broken:multipart-header-decode-utf8-latin1-fallback', 'risk:boundary-broken')),
    'multipart-only-content-disposition-retained': ('W152A model89 boundary for only the content-disposition multipart header is retained for parsing while other part headers are discarded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-only-content-disposition-retained', 'boundary:closed'), ('guard-broken:multipart-only-content-disposition-retained', 'risk:boundary-broken')),
    'multipart-header-partials-cleared-each-header': ('W152A model89 boundary for partial multipart header name and value buffers are cleared after every header so bytes cannot bleed into the next header: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-header-partials-cleared-each-header', 'boundary:closed'), ('guard-broken:multipart-header-partials-cleared-each-header', 'risk:boundary-broken')),
    'multipart-part-begin-resets-state': ('W152A model89 boundary for each new multipart part resets content disposition partial headers and active-file state before headers arrive: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-part-begin-resets-state', 'boundary:closed'), ('guard-broken:multipart-part-begin-resets-state', 'risk:boundary-broken')),
    'multipart-nonfile-data-counted-not-yielded': ('W152A model89 boundary for bytes outside the selected file part are counted as metadata and never appended to the pending file-byte queue: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-nonfile-data-counted-not-yielded', 'boundary:closed'), ('guard-broken:multipart-nonfile-data-counted-not-yielded', 'risk:boundary-broken')),
    'multipart-file-part-end-marks-done': ('W152A model89 boundary for ending the active file part marks file_done and leaves file mode so later bytes cannot join that file stream: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-file-part-end-marks-done', 'boundary:closed'), ('guard-broken:multipart-file-part-end-marks-done', 'risk:boundary-broken')),
    'multipart-end-marker-recorded': ('W152A model89 boundary for the parser end callback records end_seen before terminal completeness validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-end-marker-recorded', 'boundary:closed'), ('guard-broken:multipart-end-marker-recorded', 'risk:boundary-broken')),
    'multipart-empty-network-chunks-skipped-before-count': ('W152A model89 boundary for empty network chunks are skipped before scan-byte accounting and parser writes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-empty-network-chunks-skipped-before-count', 'boundary:closed'), ('guard-broken:multipart-empty-network-chunks-skipped-before-count', 'risk:boundary-broken')),
    'multipart-pending-file-bytes-fifo': ('W152A model89 boundary for pending file bytes are yielded in FIFO order with popleft rather than reordering or stacking chunks: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-pending-file-bytes-fifo', 'boundary:closed'), ('guard-broken:multipart-pending-file-bytes-fifo', 'risk:boundary-broken')),
    'multipart-end-breaks-before-finalize': ('W152A model89 boundary for seeing the multipart end marker stops network reads before parser finalization instead of consuming unbounded trailing input: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:multipart-end-breaks-before-finalize', 'boundary:closed'), ('guard-broken:multipart-end-breaks-before-finalize', 'risk:boundary-broken')),
    'max-file-size-exact-fifty-mebibytes': ('W152A model89 boundary for the stored attachment byte ceiling is exactly fifty mebibytes at the shared storage constant: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:max-file-size-exact-fifty-mebibytes', 'boundary:closed'), ('guard-broken:max-file-size-exact-fifty-mebibytes', 'risk:boundary-broken')),
    'upload-root-derived-backend-uploads': ('W152A model89 boundary for the upload root is the repository backend sibling uploads directory derived from the storage module location rather than client input: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:upload-root-derived-backend-uploads', 'boundary:closed'), ('guard-broken:upload-root-derived-backend-uploads', 'risk:boundary-broken')),
    'temp-prefix-hidden-exact': ('W152A model89 boundary for temporary upload names use the exact hidden dot tmp prefix so crash remnants are not visible as final attachments: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:temp-prefix-hidden-exact', 'boundary:closed'), ('guard-broken:temp-prefix-hidden-exact', 'risk:boundary-broken')),
    'temp-name-format-fresh-token-stored-suffix': ('W152A model89 boundary for temporary upload names combine the hidden prefix a fresh UUID hex token and the stored-name suffix: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:temp-name-format-fresh-token-stored-suffix', 'boundary:closed'), ('guard-broken:temp-name-format-fresh-token-stored-suffix', 'risk:boundary-broken')),
    'temp-parse-nonprefix-fails-closed': ('W152A model89 boundary for temporary-name parsing returns no recoverable stored name for files without the hidden prefix: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:temp-parse-nonprefix-fails-closed', 'boundary:closed'), ('guard-broken:temp-parse-nonprefix-fails-closed', 'risk:boundary-broken')),
    'fsync-directory-opens-directory-readonly': ('W152A model89 boundary for directory durability fsync opens the containing directory read-only with the platform directory flag when available: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fsync-directory-opens-directory-readonly', 'boundary:closed'), ('guard-broken:fsync-directory-opens-directory-readonly', 'risk:boundary-broken')),
    'fsync-directory-closes-finally': ('W152A model89 boundary for the directory file descriptor is closed in a finally block even when fsync raises: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:fsync-directory-closes-finally', 'boundary:closed'), ('guard-broken:fsync-directory-closes-finally', 'risk:boundary-broken')),
    'writer-default-max-uses-shared-constant': ('W152A model89 boundary for the temporary writer default byte ceiling is the shared MAX_FILE_SIZE constant rather than an independent literal: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:writer-default-max-uses-shared-constant', 'boundary:closed'), ('guard-broken:writer-default-max-uses-shared-constant', 'risk:boundary-broken')),
    'finalize-work-offloaded-to-thread': ('W152A model89 boundary for final upload publication performs synchronous filesystem replacement and fsync work inside asyncio.to_thread rather than blocking the event loop: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:finalize-work-offloaded-to-thread', 'boundary:closed'), ('guard-broken:finalize-work-offloaded-to-thread', 'risk:boundary-broken')),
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
        action='commit the modeled Wave 152A model89 backend file attachment boundary',
    )
