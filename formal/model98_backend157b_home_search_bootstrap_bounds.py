"""Wave 161A model98 backend Wave 157B home aggregation, room bootstrap, search, settings, knowledge, and routine boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 160A baseline 5,551 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave161a-backend157b-home-search-bootstrap-boundary'

CASE_ORDER = (
    'home-core-columns-sort-order-through-seat-totals',
    'home-strict-output-extra-forbid',
    'home-response-shape-exact-five',
    'home-candidates-lookahead-then-page-cte',
    'home-human-count-nonagent-accessible-grouped',
    'home-seat-owner-coalesce-helper-user',
    'home-seat-window-live-paused-status-totals',
    'home-seat-rank-created-id-cap20',
    'home-union-three-sections-single-execute',
    'home-workstates-owner-member-live-refs-only',
    'home-workstates-canonical-dedupe-idle-fallback',
    'home-workstates-counts-known-states-only',
    'home-redemption-rank-count-owner-pending-cap',
    'home-redemption-token-dropped-names-added',
    'home-activity-limit-five-count-len',
    'bootstrap-member-seat-columns-permission-through-display',
    'bootstrap-response-shape-exact-seven',
    'bootstrap-resolution-exact-or-single-active-name',
    'bootstrap-access-pending-unexpired-structured',
    'bootstrap-permission-outerjoin-current-user',
    'bootstrap-member-seat-one-union-execute',
    'bootstrap-member-projection-iso-created',
    'bootstrap-seat-owner-coalesce-sorted-created-id',
    'bootstrap-seat-view-zips-sorted-object-row',
    'bootstrap-workstates-owner-member-allseats-removed-idle',
    'bootstrap-task-sql-redaction-literals',
    'bootstrap-task-rank-desc-id-cap50',
    'bootstrap-owner-redemption-join-pending-cap50',
    'bootstrap-redemption-token-owner-response-iso',
    'bootstrap-tail-execute-once-section-order',
    'search-query-forbidden-categories-joiners',
    'search-whitespace-only-rejected',
    'search-pagination-canonical-before-resolution',
    'search-xmtp-empty-before-query-validation',
    'search-cutoff-single-instant-overrides-filter',
    'search-window-count-deep-fallback-same-filters',
    'search-like-escape-content-sender-backslash',
    'pagination-boundary-string-or-exact-int',
    'pagination-query-absent-single-canonical-or-false',
    'metadata-shared-categories-conditional-whitespace',
    'metadata-nonstring-and-forbidden-rejected',
    'rooms-cursor-validated-total-order',
    'settings-safe-keys-exact-six',
    'settings-forbidden-key-names-normalized-parts',
    'settings-depth-six-both-walkers',
    'settings-template-key-nonblank64-metadata',
    'settings-house-rules-list-notes-multiline-clean',
    'settings-team-config-multiline-clean-bounded',
    'settings-default-rounds-int-not-bool-bounded',
    'settings-validation-serialized-size-before-schema',
    'settings-write-validations-before-version-mutation',
    'settings-routine-seat-live-exactly-one-before-write',
    'room-get-exact-id-or-unique-active-name-permission',
    'knowledge-title-metadata-singleline',
    'knowledge-content-metadata-multiline',
    'knowledge-list-pagination-before-auth',
    'knowledge-search-role-transport-before-clean',
    'knowledge-create-service-commit-parameter-flush',
    'correction-validator-rule-only-multiline',
    'correction-source-approval-room-checked',
    'correction-idempotent-reuse-before-write',
    'correction-xmtp-no-knowledge-doc',
    'correction-doc-settings-one-transaction',
    'correction-entry-author-current-fields',
    'routine-state-two-constant-queries',
    'routine-state-next-none-disabled',
    'routine-manual-owner-lock-commit-before-broadcast',
    'routine-process-manual-label-unique-scheduled-slot',
    'routine-monitor-baseline-quiet-no-dispatch',
    'routine-process-xmtp-empty-query-no-delivery',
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
    'home-core-columns-sort-order-through-seat-totals': ('W161A model98 boundary for the home summary union declares one typed column contract spanning room paging fields seat fields and all six per-room seat totals: the anchored production guard preserves the modeled boundary', ('guard:home-core-columns-sort-order-through-seat-totals', 'boundary:closed'), ('guard-broken:home-core-columns-sort-order-through-seat-totals', 'risk:boundary-broken')),
    'home-strict-output-extra-forbid': ('W161A model98 boundary for every home summary output schema inherits a strict base that forbids undeclared extra keys: the anchored production guard preserves the modeled boundary', ('guard:home-strict-output-extra-forbid', 'boundary:closed'), ('guard-broken:home-strict-output-extra-forbid', 'risk:boundary-broken')),
    'home-response-shape-exact-five': ('W161A model98 boundary for the home summary response carries exactly the room page room summaries aggregate work summary lookahead flag and optional cursor fields: the anchored production guard preserves the modeled boundary', ('guard:home-response-shape-exact-five', 'boundary:closed'), ('guard-broken:home-response-shape-exact-five', 'risk:boundary-broken')),
    'home-candidates-lookahead-then-page-cte': ('W161A model98 boundary for home paging first reads one lookahead candidate and then exposes only rows whose total-order rank is inside the page through a second common table expression: the anchored production guard preserves the modeled boundary', ('guard:home-candidates-lookahead-then-page-cte', 'boundary:closed'), ('guard-broken:home-candidates-lookahead-then-page-cte', 'risk:boundary-broken')),
    'home-human-count-nonagent-accessible-grouped': ('W161A model98 boundary for home human member counts join the visible-page room set count only non-agent users and group those counts by room: the anchored production guard preserves the modeled boundary', ('guard:home-human-count-nonagent-accessible-grouped', 'boundary:closed'), ('guard-broken:home-human-count-nonagent-accessible-grouped', 'risk:boundary-broken')),
    'home-seat-owner-coalesce-helper-user': ('W161A model98 boundary for home seat ownership coalesces the helper device owner before the agent user owner in the same seat row: the anchored production guard preserves the modeled boundary', ('guard:home-seat-owner-coalesce-helper-user', 'boundary:closed'), ('guard-broken:home-seat-owner-coalesce-helper-user', 'risk:boundary-broken')),
    'home-seat-window-live-paused-status-totals': ('W161A model98 boundary for home seat aggregation computes live paused-live pending added and removed totals as per-room window sums in the same seat scan: the anchored production guard preserves the modeled boundary', ('guard:home-seat-window-live-paused-status-totals', 'boundary:closed'), ('guard-broken:home-seat-window-live-paused-status-totals', 'risk:boundary-broken')),
    'home-seat-rank-created-id-cap20': ('W161A model98 boundary for home seats are ranked inside each room by creation time and seat id and only ranks through twenty enter the union: the anchored production guard preserves the modeled boundary', ('guard:home-seat-rank-created-id-cap20', 'boundary:closed'), ('guard-broken:home-seat-rank-created-id-cap20', 'risk:boundary-broken')),
    'home-union-three-sections-single-execute': ('W161A model98 boundary for home room member-count and seat sections are combined in one union_all and read with one database execution: the anchored production guard preserves the modeled boundary', ('guard:home-union-three-sections-single-execute', 'boundary:closed'), ('guard-broken:home-union-three-sections-single-execute', 'risk:boundary-broken')),
    'home-workstates-owner-member-live-refs-only': ('W161A model98 boundary for home work-state reads are requested only for owner or member rooms and only for seats without a removal timestamp: the anchored production guard preserves the modeled boundary', ('guard:home-workstates-owner-member-live-refs-only', 'boundary:closed'), ('guard-broken:home-workstates-owner-member-live-refs-only', 'risk:boundary-broken')),
    'home-workstates-canonical-dedupe-idle-fallback': ('W161A model98 boundary for home work-state aggregation deduplicates canonical seat references ignores nonmember rooms and falls back to an idle record when no stored state exists: the anchored production guard preserves the modeled boundary', ('guard:home-workstates-canonical-dedupe-idle-fallback', 'boundary:closed'), ('guard-broken:home-workstates-canonical-dedupe-idle-fallback', 'risk:boundary-broken')),
    'home-workstates-counts-known-states-only': ('W161A model98 boundary for home work-state counts increment only the closed working blocked and needs-review keys in both per-room and total counters: the anchored production guard preserves the modeled boundary', ('guard:home-workstates-counts-known-states-only', 'boundary:closed'), ('guard-broken:home-workstates-counts-known-states-only', 'risk:boundary-broken')),
    'home-redemption-rank-count-owner-pending-cap': ('W161A model98 boundary for owner home redemptions rank pending rows newest first with the id tie-breaker count the whole pending room partition and expose only ranks through twenty: the anchored production guard preserves the modeled boundary', ('guard:home-redemption-rank-count-owner-pending-cap', 'boundary:closed'), ('guard-broken:home-redemption-rank-count-owner-pending-cap', 'risk:boundary-broken')),
    'home-redemption-token-dropped-names-added': ('W161A model98 boundary for home redemption serialization removes the invite token before adding only display-name and username metadata: the anchored production guard preserves the modeled boundary', ('guard:home-redemption-token-dropped-names-added', 'boundary:closed'), ('guard-broken:home-redemption-token-dropped-names-added', 'risk:boundary-broken')),
    'home-activity-limit-five-count-len': ('W161A model98 boundary for home activity summaries use the shared five-item per-room batch and report the count as the exact length of the returned item list: the anchored production guard preserves the modeled boundary', ('guard:home-activity-limit-five-count-len', 'boundary:closed'), ('guard-broken:home-activity-limit-five-count-len', 'risk:boundary-broken')),
    'bootstrap-member-seat-columns-permission-through-display': ('W161A model98 boundary for the bootstrap member-seat union declares a typed column contract spanning permission identity member projection seat lifecycle ownership and display metadata: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-member-seat-columns-permission-through-display', 'boundary:closed'), ('guard-broken:bootstrap-member-seat-columns-permission-through-display', 'risk:boundary-broken')),
    'bootstrap-response-shape-exact-seven': ('W161A model98 boundary for the bootstrap response carries exactly room caller role permissions seats optional work states pending redemptions and tasks: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-response-shape-exact-seven', 'boundary:closed'), ('guard-broken:bootstrap-response-shape-exact-seven', 'risk:boundary-broken')),
    'bootstrap-resolution-exact-or-single-active-name': ('W161A model98 boundary for bootstrap room resolution orders an exact id first reads at most two rows and accepts otherwise only one unique active-name match: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-resolution-exact-or-single-active-name', 'boundary:closed'), ('guard-broken:bootstrap-resolution-exact-or-single-active-name', 'risk:boundary-broken')),
    'bootstrap-access-pending-unexpired-structured': ('W161A model98 boundary for bootstrap access denial probes the current user pending unexpired redemption in the room and returns the structured pending-approval conflict detail before the generic denial: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-access-pending-unexpired-structured', 'boundary:closed'), ('guard-broken:bootstrap-access-pending-unexpired-structured', 'risk:boundary-broken')),
    'bootstrap-permission-outerjoin-current-user': ('W161A model98 boundary for bootstrap resolution outer-joins only the permission row belonging to both the candidate room and the authenticated user: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-permission-outerjoin-current-user', 'boundary:closed'), ('guard-broken:bootstrap-permission-outerjoin-current-user', 'risk:boundary-broken')),
    'bootstrap-member-seat-one-union-execute': ('W161A model98 boundary for bootstrap member and seat sections are read through one union_all statement whose rows are materialized once as mappings: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-member-seat-one-union-execute', 'boundary:closed'), ('guard-broken:bootstrap-member-seat-one-union-execute', 'risk:boundary-broken')),
    'bootstrap-member-projection-iso-created': ('W161A model98 boundary for bootstrap member projection copies the permission and user fields explicitly and serializes the permission creation timestamp as ISO text: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-member-projection-iso-created', 'boundary:closed'), ('guard-broken:bootstrap-member-projection-iso-created', 'risk:boundary-broken')),
    'bootstrap-seat-owner-coalesce-sorted-created-id': ('W161A model98 boundary for bootstrap seats coalesce helper-device ownership before user ownership and sort by creation time with the seat-id tie-breaker: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-seat-owner-coalesce-sorted-created-id', 'boundary:closed'), ('guard-broken:bootstrap-seat-owner-coalesce-sorted-created-id', 'risk:boundary-broken')),
    'bootstrap-seat-view-zips-sorted-object-row': ('W161A model98 boundary for bootstrap seat views are constructed by zipping each canonically sorted lightweight seat object with its corresponding union row metadata: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-seat-view-zips-sorted-object-row', 'boundary:closed'), ('guard-broken:bootstrap-seat-view-zips-sorted-object-row', 'risk:boundary-broken')),
    'bootstrap-workstates-owner-member-allseats-removed-idle': ('W161A model98 boundary for bootstrap work states exist only for owner or member callers include every projected seat and force removed seats to the idle fallback even when a stored record exists: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-workstates-owner-member-allseats-removed-idle', 'boundary:closed'), ('guard-broken:bootstrap-workstates-owner-member-allseats-removed-idle', 'risk:boundary-broken')),
    'bootstrap-task-sql-redaction-literals': ('W161A model98 boundary for encrypted bootstrap rooms substitute an empty SQL literal for task query and a typed null SQL literal for task result before the union is built: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-task-sql-redaction-literals', 'boundary:closed'), ('guard-broken:bootstrap-task-sql-redaction-literals', 'risk:boundary-broken')),
    'bootstrap-task-rank-desc-id-cap50': ('W161A model98 boundary for bootstrap tasks rank newest first with the task-id tie-breaker and admit only sort orders through fifty into the tagged tail branch: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-task-rank-desc-id-cap50', 'boundary:closed'), ('guard-broken:bootstrap-task-rank-desc-id-cap50', 'risk:boundary-broken')),
    'bootstrap-owner-redemption-join-pending-cap50': ('W161A model98 boundary for bootstrap pending redemptions are added only for an owner join through the room invite filter pending status and cap the ranked branch at fifty: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-owner-redemption-join-pending-cap50', 'boundary:closed'), ('guard-broken:bootstrap-owner-redemption-join-pending-cap50', 'risk:boundary-broken')),
    'bootstrap-redemption-token-owner-response-iso': ('W161A model98 boundary for bootstrap owner redemption rows explicitly carry the redemption token and null-safe ISO decision expiration and creation timestamps inside the strict response object: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-redemption-token-owner-response-iso', 'boundary:closed'), ('guard-broken:bootstrap-redemption-token-owner-response-iso', 'risk:boundary-broken')),
    'bootstrap-tail-execute-once-section-order': ('W161A model98 boundary for bootstrap executes the redemption task tail once and independently restores sort order inside each tagged section before response construction: the anchored production guard preserves the modeled boundary', ('guard:bootstrap-tail-execute-once-section-order', 'boundary:closed'), ('guard-broken:bootstrap-tail-execute-once-section-order', 'risk:boundary-broken')),
    'search-query-forbidden-categories-joiners': ('W161A model98 boundary for room search admits the two zero-width joiners and rejects every other character in the closed control format surrogate and Unicode line-or-paragraph separator categories: the anchored production guard preserves the modeled boundary', ('guard:search-query-forbidden-categories-joiners', 'boundary:closed'), ('guard-broken:search-query-forbidden-categories-joiners', 'risk:boundary-broken')),
    'search-whitespace-only-rejected': ('W161A model98 boundary for room search rejects a query whose stripped form is empty before it can reach the LIKE matcher: the anchored production guard preserves the modeled boundary', ('guard:search-whitespace-only-rejected', 'boundary:closed'), ('guard-broken:search-whitespace-only-rejected', 'risk:boundary-broken')),
    'search-pagination-canonical-before-resolution': ('W161A model98 boundary for room search rejects non-canonical limit or offset query text before resolving the room or consulting authorization state: the anchored production guard preserves the modeled boundary', ('guard:search-pagination-canonical-before-resolution', 'boundary:closed'), ('guard-broken:search-pagination-canonical-before-resolution', 'risk:boundary-broken')),
    'search-xmtp-empty-before-query-validation': ('W161A model98 boundary for authorized encrypted-room search returns the zero-row body-not-on-hub response before plaintext query validation or any LIKE work is attempted: the anchored production guard preserves the modeled boundary', ('guard:search-xmtp-empty-before-query-validation', 'boundary:closed'), ('guard-broken:search-xmtp-empty-before-query-validation', 'risk:boundary-broken')),
    'search-cutoff-single-instant-overrides-filter': ('W161A model98 boundary for room search captures the retention cutoff once and replaces the initial retention predicate so the window count page and fallback count share one instant: the anchored production guard preserves the modeled boundary', ('guard:search-cutoff-single-instant-overrides-filter', 'boundary:closed'), ('guard-broken:search-cutoff-single-instant-overrides-filter', 'risk:boundary-broken')),
    'search-window-count-deep-fallback-same-filters': ('W161A model98 boundary for nonempty search pages take the exact window total while deep empty pages run the fallback count over the same filter list: the anchored production guard preserves the modeled boundary', ('guard:search-window-count-deep-fallback-same-filters', 'boundary:closed'), ('guard-broken:search-window-count-deep-fallback-same-filters', 'risk:boundary-broken')),
    'search-like-escape-content-sender-backslash': ('W161A model98 boundary for search input escapes backslash percent and underscore before applying explicit-backslash ILIKE predicates to both content and sender fields: the anchored production guard preserves the modeled boundary', ('guard:search-like-escape-content-sender-backslash', 'boundary:closed'), ('guard-broken:search-like-escape-content-sender-backslash', 'risk:boundary-broken')),
    'pagination-boundary-string-or-exact-int': ('W161A model98 boundary for canonical integer parsing accepts canonical integer text or an object whose exact type is int and rejects every other input shape: the anchored production guard preserves the modeled boundary', ('guard:pagination-boundary-string-or-exact-int', 'boundary:closed'), ('guard-broken:pagination-boundary-string-or-exact-int', 'risk:boundary-broken')),
    'pagination-query-absent-single-canonical-or-false': ('W161A model98 boundary for canonical query validation accepts an absent raw parameter rejects repeated values and otherwise requires parsing to the exact FastAPI integer: the anchored production guard preserves the modeled boundary', ('guard:pagination-query-absent-single-canonical-or-false', 'boundary:closed'), ('guard-broken:pagination-query-absent-single-canonical-or-false', 'risk:boundary-broken')),
    'metadata-shared-categories-conditional-whitespace': ('W161A model98 boundary for metadata text shares the exact message forbidden-category set and permits tab line feed or carriage return only when the caller explicitly allows newline-bearing metadata: the anchored production guard preserves the modeled boundary', ('guard:metadata-shared-categories-conditional-whitespace', 'boundary:closed'), ('guard-broken:metadata-shared-categories-conditional-whitespace', 'risk:boundary-broken')),
    'metadata-nonstring-and-forbidden-rejected': ('W161A model98 boundary for metadata validation rejects non-string input without coercion and rejects the whole value if any remaining character is in a forbidden Unicode category: the anchored production guard preserves the modeled boundary', ('guard:metadata-nonstring-and-forbidden-rejected', 'boundary:closed'), ('guard-broken:metadata-nonstring-and-forbidden-rejected', 'risk:boundary-broken')),
    'rooms-cursor-validated-total-order': ('W161A model98 boundary for room cursors must be padded validated base64 JSON pairs containing a timezone-aware datetime and a bounded NUL-free room id before becoming the exact created-at then id total-order predicate: the anchored production guard preserves the modeled boundary', ('guard:rooms-cursor-validated-total-order', 'boundary:closed'), ('guard-broken:rooms-cursor-validated-total-order', 'risk:boundary-broken')),
    'settings-safe-keys-exact-six': ('W161A model98 boundary for room settings accepts exactly the six safe top-level metadata keys template_key house_rules team_config_markdown default_max_rounds suggested_scopes and routines: the anchored production guard preserves the modeled boundary', ('guard:settings-safe-keys-exact-six', 'boundary:closed'), ('guard-broken:settings-safe-keys-exact-six', 'risk:boundary-broken')),
    'settings-forbidden-key-names-normalized-parts': ('W161A model98 boundary for settings plaintext-carrier detection lowercases and strips keys splits alphanumeric parts and rejects exact or embedded forbidden content body secret key transcript note and related names outside the schema exemptions: the anchored production guard preserves the modeled boundary', ('guard:settings-forbidden-key-names-normalized-parts', 'boundary:closed'), ('guard-broken:settings-forbidden-key-names-normalized-parts', 'risk:boundary-broken')),
    'settings-depth-six-both-walkers': ('W161A model98 boundary for both settings scope walking and plaintext-carrier walking reject nesting deeper than six levels: the anchored production guard preserves the modeled boundary', ('guard:settings-depth-six-both-walkers', 'boundary:closed'), ('guard-broken:settings-depth-six-both-walkers', 'risk:boundary-broken')),
    'settings-template-key-nonblank64-metadata': ('W161A model98 boundary for a settings template key must be a nonblank string of at most sixty-four characters that also passes the single-line metadata Unicode boundary: the anchored production guard preserves the modeled boundary', ('guard:settings-template-key-nonblank64-metadata', 'boundary:closed'), ('guard-broken:settings-template-key-nonblank64-metadata', 'risk:boundary-broken')),
    'settings-house-rules-list-notes-multiline-clean': ('W161A model98 boundary for legacy list-shaped house rules cap count and note length and require every note to pass metadata validation with newline-bearing markdown explicitly allowed: the anchored production guard preserves the modeled boundary', ('guard:settings-house-rules-list-notes-multiline-clean', 'boundary:closed'), ('guard-broken:settings-house-rules-list-notes-multiline-clean', 'risk:boundary-broken')),
    'settings-team-config-multiline-clean-bounded': ('W161A model98 boundary for team configuration markdown is a bounded string that passes metadata validation with newline-bearing markdown explicitly allowed: the anchored production guard preserves the modeled boundary', ('guard:settings-team-config-multiline-clean-bounded', 'boundary:closed'), ('guard-broken:settings-team-config-multiline-clean-bounded', 'risk:boundary-broken')),
    'settings-default-rounds-int-not-bool-bounded': ('W161A model98 boundary for default maximum rounds must be a true integer rather than a bool inside the configured positive range: the anchored production guard preserves the modeled boundary', ('guard:settings-default-rounds-int-not-bool-bounded', 'boundary:closed'), ('guard-broken:settings-default-rounds-int-not-bool-bounded', 'risk:boundary-broken')),
    'settings-validation-serialized-size-before-schema': ('W161A model98 boundary for settings validation first proves JSON serializability and the eight-KiB UTF-8 size bound before safe-schema plaintext scope and forbidden-token validation return the same object: the anchored production guard preserves the modeled boundary', ('guard:settings-validation-serialized-size-before-schema', 'boundary:closed'), ('guard-broken:settings-validation-serialized-size-before-schema', 'risk:boundary-broken')),
    'settings-write-validations-before-version-mutation': ('W161A model98 boundary for a settings write performs routine-seat validation full payload validation and the signed thirty-one-bit version-cap rejection before assigning settings_json incrementing the version or committing: the anchored production guard preserves the modeled boundary', ('guard:settings-write-validations-before-version-mutation', 'boundary:closed'), ('guard-broken:settings-write-validations-before-version-mutation', 'risk:boundary-broken')),
    'settings-routine-seat-live-exactly-one-before-write': ('W161A model98 boundary for routine settings pre-validation resolves a nonempty seat reference through the engine and rejects the write unless exactly one live seat in the same room matches: the anchored production guard preserves the modeled boundary', ('guard:settings-routine-seat-live-exactly-one-before-write', 'boundary:closed'), ('guard-broken:settings-routine-seat-live-exactly-one-before-write', 'risk:boundary-broken')),
    'room-get-exact-id-or-unique-active-name-permission': ('W161A model98 boundary for room detail resolution outer-joins the caller permission row orders exact id before active-name matches reads two rows and accepts a nonexact row only when it is unique: the anchored production guard preserves the modeled boundary', ('guard:room-get-exact-id-or-unique-active-name-permission', 'boundary:closed'), ('guard-broken:room-get-exact-id-or-unique-active-name-permission', 'risk:boundary-broken')),
    'knowledge-title-metadata-singleline': ('W161A model98 boundary for knowledge document titles use the strict metadata Unicode boundary without the newline allowance: the anchored production guard preserves the modeled boundary', ('guard:knowledge-title-metadata-singleline', 'boundary:closed'), ('guard-broken:knowledge-title-metadata-singleline', 'risk:boundary-broken')),
    'knowledge-content-metadata-multiline': ('W161A model98 boundary for knowledge document content uses the metadata Unicode boundary with newline-bearing markdown explicitly allowed: the anchored production guard preserves the modeled boundary', ('guard:knowledge-content-metadata-multiline', 'boundary:closed'), ('guard-broken:knowledge-content-metadata-multiline', 'risk:boundary-broken')),
    'knowledge-list-pagination-before-auth': ('W161A model98 boundary for knowledge listing rejects non-canonical pagination before role resolution encrypted-room probing or document querying: the anchored production guard preserves the modeled boundary', ('guard:knowledge-list-pagination-before-auth', 'boundary:closed'), ('guard-broken:knowledge-list-pagination-before-auth', 'risk:boundary-broken')),
    'knowledge-search-role-transport-before-clean': ('W161A model98 boundary for knowledge search authorizes the caller and applies the encrypted-room body-not-on-hub gate before validating or using the plaintext query: the anchored production guard preserves the modeled boundary', ('guard:knowledge-search-role-transport-before-clean', 'boundary:closed'), ('guard-broken:knowledge-search-role-transport-before-clean', 'risk:boundary-broken')),
    'knowledge-create-service-commit-parameter-flush': ('W161A model98 boundary for knowledge document creation keeps the default committing behavior but lets a caller request commit false so the row is only flushed into the caller transaction: the anchored production guard preserves the modeled boundary', ('guard:knowledge-create-service-commit-parameter-flush', 'boundary:closed'), ('guard-broken:knowledge-create-service-commit-parameter-flush', 'risk:boundary-broken')),
    'correction-validator-rule-only-multiline': ('W161A model98 boundary for correction text strips both fields requires nonempty cleaned text and allows newline-bearing metadata only for rule_text never for the title: the anchored production guard preserves the modeled boundary', ('guard:correction-validator-rule-only-multiline', 'boundary:closed'), ('guard-broken:correction-validator-rule-only-multiline', 'risk:boundary-broken')),
    'correction-source-approval-room-checked': ('W161A model98 boundary for a correction tied to a source approval reloads that approval and rejects it unless it belongs to the same room: the anchored production guard preserves the modeled boundary', ('guard:correction-source-approval-room-checked', 'boundary:closed'), ('guard-broken:correction-source-approval-room-checked', 'risk:boundary-broken')),
    'correction-idempotent-reuse-before-write': ('W161A model98 boundary for correction creation scans existing room corrections for the same source approval and returns that entry as reused before any version check document write settings mutation or commit: the anchored production guard preserves the modeled boundary', ('guard:correction-idempotent-reuse-before-write', 'boundary:closed'), ('guard-broken:correction-idempotent-reuse-before-write', 'risk:boundary-broken')),
    'correction-xmtp-no-knowledge-doc': ('W161A model98 boundary for correction creation writes a knowledge document only when the room transport is not xmtp so encrypted-room rule text never creates a Hub plaintext body: the anchored production guard preserves the modeled boundary', ('guard:correction-xmtp-no-knowledge-doc', 'boundary:closed'), ('guard-broken:correction-xmtp-no-knowledge-doc', 'risk:boundary-broken')),
    'correction-doc-settings-one-transaction': ('W161A model98 boundary for correction creation when a non-XMTP knowledge document is needed flushes it without committing then validates assigns versions and commits the settings update in the same outer transaction: the anchored production guard preserves the modeled boundary', ('guard:correction-doc-settings-one-transaction', 'boundary:closed'), ('guard-broken:correction-doc-settings-one-transaction', 'risk:boundary-broken')),
    'correction-entry-author-current-fields': ('W161A model98 boundary for a stored correction entry carries the cleaned title rule text authenticated author source approval document id and a fresh UTC creation timestamp rather than caller-supplied authorship: the anchored production guard preserves the modeled boundary', ('guard:correction-entry-author-current-fields', 'boundary:closed'), ('guard-broken:correction-entry-author-current-fields', 'risk:boundary-broken')),
    'routine-state-two-constant-queries': ('W161A model98 boundary for routine state derives latest runs with one ranked per-routine query and today counts with one grouped bounded-day query regardless of routine count: the anchored production guard preserves the modeled boundary', ('guard:routine-state-two-constant-queries', 'boundary:closed'), ('guard-broken:routine-state-two-constant-queries', 'risk:boundary-broken')),
    'routine-state-next-none-disabled': ('W161A model98 boundary for routine state computes a next slot only for an enabled routine and emits null next_run_at for disabled definitions: the anchored production guard preserves the modeled boundary', ('guard:routine-state-next-none-disabled', 'boundary:closed'), ('guard-broken:routine-state-next-none-disabled', 'risk:boundary-broken')),
    'routine-manual-owner-lock-commit-before-broadcast': ('W161A model98 boundary for manual routine execution requires owner permission locks the room row processes a manual slot commits the transaction and only then broadcasts outcome frames with failures ignored: the anchored production guard preserves the modeled boundary', ('guard:routine-manual-owner-lock-commit-before-broadcast', 'boundary:closed'), ('guard-broken:routine-manual-owner-lock-commit-before-broadcast', 'risk:boundary-broken')),
    'routine-process-manual-label-unique-scheduled-slot': ('W161A model98 boundary for routine event labels use a unique manual timestamp-plus-uuid form for explicit runs and the canonical minute-precision slot label for scheduled runs: the anchored production guard preserves the modeled boundary', ('guard:routine-process-manual-label-unique-scheduled-slot', 'boundary:closed'), ('guard-broken:routine-process-manual-label-unique-scheduled-slot', 'risk:boundary-broken')),
    'routine-monitor-baseline-quiet-no-dispatch': ('W161A model98 boundary for monitor routines reconstruct counts at the current instant and previous baseline event then persist a quiet event without dispatch when no baseline exists or the metadata counts are unchanged: the anchored production guard preserves the modeled boundary', ('guard:routine-monitor-baseline-quiet-no-dispatch', 'boundary:closed'), ('guard-broken:routine-monitor-baseline-quiet-no-dispatch', 'risk:boundary-broken')),
    'routine-process-xmtp-empty-query-no-delivery': ('W161A model98 boundary for encrypted-room routine dispatch creates the task with an empty Hub query inside the xmtp branch while the plaintext source-message and delivery path exists only in the non-xmtp branch: the anchored production guard preserves the modeled boundary', ('guard:routine-process-xmtp-empty-query-no-delivery', 'boundary:closed'), ('guard-broken:routine-process-xmtp-empty-query-no-delivery', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model98-backend157b-home-search-bootstrap[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 161A model98 backend home search bootstrap boundary',
    )
