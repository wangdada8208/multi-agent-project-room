"""Wave 150A model87 A2A cursor, expiry, and discovery safety bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main 44ed7bc (Wave 146B 7a366c6 backend A2A cursor/discovery hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave150a-backend146b-cursor-discovery-boundary'

CASE_ORDER = (
    'token-valid-status-closed-includes-queued',
    'token-json-base64-urlsafe',
    'token-nondict-reset',
    'token-page-exact-int',
    'token-page-range-million',
    'token-context-type-exact',
    'token-status-membership-exact',
    'token-errors-reset-page1-none',
    'list-uses-decode-helper',
    'page-size-invalid-default100',
    'page-size-cap1000',
    'explicit-status-closed-mapping',
    'token-status-fallback',
    'explicit-context-wins-token',
    'single-fetch-limit-plus-one',
    'explicit-offset-preserves-window',
    'has-more-extra-row-exact',
    'page-tasks-slice-limit',
    'next-token-only-has-more',
    'next-token-page-context-status-compact-json',
    'next-token-base64-urlsafe',
    'events-afterseq-type-positive',
    'events-limit-type-default-clamped',
    'listtasks-page-limit-type-clamped',
    'listtasks-invalid-offset-recomputed',
    'listtasks-filter-type-drop',
    'expiry-timeout-int-nonnegative',
    'expiry-timeout-zero-immediate-cutoff',
    'expiry-selects-submitted-working-only',
    'expiry-failtask-success-only',
    'card-skills-object-list-only',
    'register-validates-before-probe',
    'probe-paths-exact-order',
    'probe-only-200-breaks',
    'probe-exceptions-fallback-empty',
    'identity-conflict-rowcount-rollback403',
    'existing-record-skills-active-refresh',
    'same-name-other-url-deactivated',
    'find-by-name-latest-active-limit1',
    'list-available-dedupe-first-name-winner',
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
    'token-valid-status-closed-includes-queued': ('W150A model87 boundary for a page-token status is limited to the exact internal status set derived from the SDK mapping plus queued: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-valid-status-closed-includes-queued', 'boundary:closed'), ('guard-broken:token-valid-status-closed-includes-queued', 'risk:boundary-broken')),
    'token-json-base64-urlsafe': ('W150A model87 boundary for list cursors are opaque base64url encoded JSON objects decoded through the exact urlsafe base64 and JSON pipeline: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-json-base64-urlsafe', 'boundary:closed'), ('guard-broken:token-json-base64-urlsafe', 'risk:boundary-broken')),
    'token-nondict-reset': ('W150A model87 boundary for decoded cursor values that are not dictionaries are rejected and reset rather than indexed or trusted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-nondict-reset', 'boundary:closed'), ('guard-broken:token-nondict-reset', 'risk:boundary-broken')),
    'token-page-exact-int': ('W150A model87 boundary for cursor page numbers must be true integers so booleans floats and numeric strings cannot become SQL pagination binds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-page-exact-int', 'boundary:closed'), ('guard-broken:token-page-exact-int', 'risk:boundary-broken')),
    'token-page-range-million': ('W150A model87 boundary for cursor pages are accepted only from one through one million and forged huge pages return to page one: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-page-range-million', 'boundary:closed'), ('guard-broken:token-page-range-million', 'risk:boundary-broken')),
    'token-context-type-exact': ('W150A model87 boundary for a cursor context_id is honored only when it is None or a real string: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-context-type-exact', 'boundary:closed'), ('guard-broken:token-context-type-exact', 'risk:boundary-broken')),
    'token-status-membership-exact': ('W150A model87 boundary for a cursor status is honored only when it is None or an exact member of the closed internal status set: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-status-membership-exact', 'boundary:closed'), ('guard-broken:token-status-membership-exact', 'risk:boundary-broken')),
    'token-errors-reset-page1-none': ('W150A model87 boundary for malformed base64 JSON missing keys bad types or Unicode failures reset the cursor atomically to page one with no token filters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-errors-reset-page1-none', 'boundary:closed'), ('guard-broken:token-errors-reset-page1-none', 'risk:boundary-broken')),
    'list-uses-decode-helper': ('W150A model87 boundary for the SDK list path trims the client page token and delegates all trust decisions to the strict decode helper before any SQL read: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:list-uses-decode-helper', 'boundary:closed'), ('guard-broken:list-uses-decode-helper', 'risk:boundary-broken')),
    'page-size-invalid-default100': ('W150A model87 boundary for missing zero or negative page sizes fall back to the one hundred row default rather than erroring or inverting pagination: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:page-size-invalid-default100', 'boundary:closed'), ('guard-broken:page-size-invalid-default100', 'risk:boundary-broken')),
    'page-size-cap1000': ('W150A model87 boundary for accepted SDK page sizes are capped at one thousand rows before the extra-row probe is added: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:page-size-cap1000', 'boundary:closed'), ('guard-broken:page-size-cap1000', 'risk:boundary-broken')),
    'explicit-status-closed-mapping': ('W150A model87 boundary for explicit SDK status filters pass only through the closed protobuf-state to internal-status mapping: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:explicit-status-closed-mapping', 'boundary:closed'), ('guard-broken:explicit-status-closed-mapping', 'risk:boundary-broken')),
    'token-status-fallback': ('W150A model87 boundary for a validated cursor status is used only when the explicit request has no mapped status filter: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:token-status-fallback', 'boundary:closed'), ('guard-broken:token-status-fallback', 'risk:boundary-broken')),
    'explicit-context-wins-token': ('W150A model87 boundary for a non-empty explicit context_id takes precedence over the validated cursor context before either reaches SQL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:explicit-context-wins-token', 'boundary:closed'), ('guard-broken:explicit-context-wins-token', 'risk:boundary-broken')),
    'single-fetch-limit-plus-one': ('W150A model87 boundary for list pagination fetches limit plus one rows in the same filtered read so the has-more probe cannot diverge or require a second query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:single-fetch-limit-plus-one', 'boundary:closed'), ('guard-broken:single-fetch-limit-plus-one', 'risk:boundary-broken')),
    'explicit-offset-preserves-window': ('W150A model87 boundary for the extra-row read passes an explicit page-window offset so fetching limit plus one does not shift the requested page: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:explicit-offset-preserves-window', 'boundary:closed'), ('guard-broken:explicit-offset-preserves-window', 'risk:boundary-broken')),
    'has-more-extra-row-exact': ('W150A model87 boundary for has_more is exactly whether any row survives beyond the requested limit slice: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:has-more-extra-row-exact', 'boundary:closed'), ('guard-broken:has-more-extra-row-exact', 'risk:boundary-broken')),
    'page-tasks-slice-limit': ('W150A model87 boundary for the response contains only the first limit tasks even though the SQL read fetched one extra row: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:page-tasks-slice-limit', 'boundary:closed'), ('guard-broken:page-tasks-slice-limit', 'risk:boundary-broken')),
    'next-token-only-has-more': ('W150A model87 boundary for next_page_token is emitted only when the extra-row proof says another page exists: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:next-token-only-has-more', 'boundary:closed'), ('guard-broken:next-token-only-has-more', 'risk:boundary-broken')),
    'next-token-page-context-status-compact-json': ('W150A model87 boundary for the emitted cursor carries page plus one plus the exact active context and status filters in compact JSON: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:next-token-page-context-status-compact-json', 'boundary:closed'), ('guard-broken:next-token-page-context-status-compact-json', 'risk:boundary-broken')),
    'next-token-base64-urlsafe': ('W150A model87 boundary for the emitted cursor is base64url encoded so clients cannot smuggle raw JSON or whitespace through pagination state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:next-token-base64-urlsafe', 'boundary:closed'), ('guard-broken:next-token-base64-urlsafe', 'risk:boundary-broken')),
    'events-afterseq-type-positive': ('W150A model87 boundary for task-event cursors accept only true positive integers and malformed values degrade to zero instead of reaching SQL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:events-afterseq-type-positive', 'boundary:closed'), ('guard-broken:events-afterseq-type-positive', 'risk:boundary-broken')),
    'events-limit-type-default-clamped': ('W150A model87 boundary for task-event limits require true integers default to one hundred and clamp into one through one hundred: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:events-limit-type-default-clamped', 'boundary:closed'), ('guard-broken:events-limit-type-default-clamped', 'risk:boundary-broken')),
    'listtasks-page-limit-type-clamped': ('W150A model87 boundary for list_tasks page and limit require positive true integers with the limit capped at ten thousand before SQL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:listtasks-page-limit-type-clamped', 'boundary:closed'), ('guard-broken:listtasks-page-limit-type-clamped', 'risk:boundary-broken')),
    'listtasks-invalid-offset-recomputed': ('W150A model87 boundary for a missing malformed boolean or negative explicit offset is recomputed from the validated page and limit instead of reaching SQL: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:listtasks-invalid-offset-recomputed', 'boundary:closed'), ('guard-broken:listtasks-invalid-offset-recomputed', 'risk:boundary-broken')),
    'listtasks-filter-type-drop': ('W150A model87 boundary for non-string status and context filters are dropped to None rather than becoming wrong-typed SQL binds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:listtasks-filter-type-drop', 'boundary:closed'), ('guard-broken:listtasks-filter-type-drop', 'risk:boundary-broken')),
    'expiry-timeout-int-nonnegative': ('W150A model87 boundary for task expiry timeout_seconds must be a true nonnegative integer and invalid values raise before any cutoff query: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:expiry-timeout-int-nonnegative', 'boundary:closed'), ('guard-broken:expiry-timeout-int-nonnegative', 'risk:boundary-broken')),
    'expiry-timeout-zero-immediate-cutoff': ('W150A model87 boundary for timeout zero uses a zero-second timedelta so only rows strictly older than the captured current time expire immediately: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:expiry-timeout-zero-immediate-cutoff', 'boundary:closed'), ('guard-broken:expiry-timeout-zero-immediate-cutoff', 'risk:boundary-broken')),
    'expiry-selects-submitted-working-only': ('W150A model87 boundary for expiry scans only submitted and working tasks rather than queued input-required or terminal rows: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:expiry-selects-submitted-working-only', 'boundary:closed'), ('guard-broken:expiry-selects-submitted-working-only', 'risk:boundary-broken')),
    'expiry-failtask-success-only': ('W150A model87 boundary for expiry returns only rows whose fail_task compare-and-set actually reached the failed state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:expiry-failtask-success-only', 'boundary:closed'), ('guard-broken:expiry-failtask-success-only', 'risk:boundary-broken')),
    'card-skills-object-list-only': ('W150A model87 boundary for non-object agent cards and object cards whose skills value is not a list both degrade to an empty storable skill list: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:card-skills-object-list-only', 'boundary:closed'), ('guard-broken:card-skills-object-list-only', 'risk:boundary-broken')),
    'register-validates-before-probe': ('W150A model87 boundary for agent registration validates the card URL against SSRF policy before either well-known probe can initiate outbound traffic: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:register-validates-before-probe', 'boundary:closed'), ('guard-broken:register-validates-before-probe', 'risk:boundary-broken')),
    'probe-paths-exact-order': ('W150A model87 boundary for discovery probes exactly the standard well-known agent-card path and then the a2a-prefixed fallback in that order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:probe-paths-exact-order', 'boundary:closed'), ('guard-broken:probe-paths-exact-order', 'risk:boundary-broken')),
    'probe-only-200-breaks': ('W150A model87 boundary for only an HTTP 200 probe response is parsed as card data and the first success stops further probing: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:probe-only-200-breaks', 'boundary:closed'), ('guard-broken:probe-only-200-breaks', 'risk:boundary-broken')),
    'probe-exceptions-fallback-empty': ('W150A model87 boundary for probe exceptions are contained inside the fallback loop and leave card_data empty instead of escaping as registration corruption: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:probe-exceptions-fallback-empty', 'boundary:closed'), ('guard-broken:probe-exceptions-fallback-empty', 'risk:boundary-broken')),
    'identity-conflict-rowcount-rollback403': ('W150A model87 boundary for linking an existing registration to an agent identity is a conditional single-row update and any conflict rolls back with 403: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:identity-conflict-rowcount-rollback403', 'boundary:closed'), ('guard-broken:identity-conflict-rowcount-rollback403', 'risk:boundary-broken')),
    'existing-record-skills-active-refresh': ('W150A model87 boundary for re-registering an existing card replaces skills with the safe list marks it active and refreshes last_seen in one update path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:existing-record-skills-active-refresh', 'boundary:closed'), ('guard-broken:existing-record-skills-active-refresh', 'risk:boundary-broken')),
    'same-name-other-url-deactivated': ('W150A model87 boundary for creating a registration at a new URL deactivates same-name active records at different URLs before inserting the winner: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:same-name-other-url-deactivated', 'boundary:closed'), ('guard-broken:same-name-other-url-deactivated', 'risk:boundary-broken')),
    'find-by-name-latest-active-limit1': ('W150A model87 boundary for task routing lookup selects exactly one active exact-name registration ordered by newest last_seen: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:find-by-name-latest-active-limit1', 'boundary:closed'), ('guard-broken:find-by-name-latest-active-limit1', 'risk:boundary-broken')),
    'list-available-dedupe-first-name-winner': ('W150A model87 boundary for discovery listing orders active rows by name and recency then keeps only the first row for each agent name as the dedupe winner: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:list-available-dedupe-first-name-winner', 'boundary:closed'), ('guard-broken:list-available-dedupe-first-name-winner', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model87[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 150A model87 cursor discovery boundary',
    )
