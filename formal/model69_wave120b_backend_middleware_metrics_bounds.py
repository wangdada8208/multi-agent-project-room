"""Model 69 — wave120b backend middleware metrics boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave120b-backend-middleware-metrics-boundary'

CASE_ORDER = ('middleware-nonhttp-passthrough', 'middleware-transport-nul-closed', 'middleware-declared-oversize-before-body', 'middleware-invalid-content-length-not-trusted', 'middleware-cumulative-chunk-total', 'middleware-overlimit-empty-no-replay', 'middleware-replay-order-exact', 'middleware-recursive-nul-keys-values', 'middleware-depth-before-unicode', 'security-headers-replaced-atomically', 'safe-http-error-suppresses-exception', 'metrics-printable-text-bounded', 'metrics-series-shape-closed', 'metrics-empty-name-dropped', 'metrics-nonfinite-input-dropped', 'metrics-overflow-keeps-last-finite', 'metrics-series-cap-no-eviction', 'metrics-timing-samples-bounded', 'broadcast-batch-error-failclosed', 'broadcast-live-individual-check')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'middleware-nonhttp-passthrough': ('non-HTTP ASGI scopes bypass the HTTP JSON and NUL middleware unchanged', ('guard:middleware-nonhttp-passthrough', 'boundary:closed'), ('guard-broken:middleware-nonhttp-passthrough', 'risk:websocket-or-lifespan-corrupted')),
    'middleware-transport-nul-closed': ('raw or percent-encoded NUL in path or query is rejected with 422 before routing', ('guard:middleware-transport-nul-closed', 'boundary:closed'), ('guard-broken:middleware-transport-nul-closed', 'risk:embedded-nul-reaches-database')),
    'middleware-declared-oversize-before-body': ('a declared over-cap JSON body is rejected with 413 before any body chunk is consumed', ('guard:middleware-declared-oversize-before-body', 'boundary:closed'), ('guard-broken:middleware-declared-oversize-before-body', 'risk:oversized-body-consumed')),
    'middleware-invalid-content-length-not-trusted': ('malformed or negative Content-Length values are not trusted as size proof', ('guard:middleware-invalid-content-length-not-trusted', 'boundary:closed'), ('guard-broken:middleware-invalid-content-length-not-trusted', 'risk:invalid-length-preapproves-body')),
    'middleware-cumulative-chunk-total': ('every streamed JSON chunk contributes to the cumulative byte total', ('guard:middleware-cumulative-chunk-total', 'boundary:closed'), ('guard-broken:middleware-cumulative-chunk-total', 'risk:split-body-bypasses-cap')),
    'middleware-overlimit-empty-no-replay': ('an over-cap streamed body returns an empty replay buffer so no partial body reaches the route', ('guard:middleware-overlimit-empty-no-replay', 'boundary:closed'), ('guard-broken:middleware-overlimit-empty-no-replay', 'risk:partial-body-replayed')),
    'middleware-replay-order-exact': ('accepted buffered HTTP chunks replay downstream in exact original order', ('guard:middleware-replay-order-exact', 'boundary:closed'), ('guard-broken:middleware-replay-order-exact', 'risk:request-body-reordered')),
    'middleware-recursive-nul-keys-values': ('embedded NUL detection recursively covers object keys object values and nested lists', ('guard:middleware-recursive-nul-keys-values', 'boundary:closed'), ('guard-broken:middleware-recursive-nul-keys-values', 'risk:nested-nul-missed')),
    'middleware-depth-before-unicode': ('JSON depth rejection is evaluated before forbidden Unicode validation and route handling', ('guard:middleware-depth-before-unicode', 'boundary:closed'), ('guard-broken:middleware-depth-before-unicode', 'risk:deep-json-reaches-parser')),
    'security-headers-replaced-atomically': ('baseline security headers replace caller-supplied duplicates on every HTTP response', ('guard:security-headers-replaced-atomically', 'boundary:closed'), ('guard-broken:security-headers-replaced-atomically', 'risk:browser-protection-downgraded')),
    'safe-http-error-suppresses-exception': ('unhandled HTTP exceptions emit a generic 500 before response start without SQL or exception details', ('guard:safe-http-error-suppresses-exception', 'boundary:closed'), ('guard-broken:safe-http-error-suppresses-exception', 'risk:private-exception-leaks')),
    'metrics-printable-text-bounded': ('metric names and label text are length bounded and nonprintable characters are neutralized', ('guard:metrics-printable-text-bounded', 'boundary:closed'), ('guard-broken:metrics-printable-text-bounded', 'risk:exporter-control-injection')),
    'metrics-series-shape-closed': ('metric series keys cap the metric name label names label values and label count', ('guard:metrics-series-shape-closed', 'boundary:closed'), ('guard-broken:metrics-series-shape-closed', 'risk:metric-cardinality-explosion')),
    'metrics-empty-name-dropped': ('an empty normalized metric name is dropped before registry insertion', ('guard:metrics-empty-name-dropped', 'boundary:closed'), ('guard-broken:metrics-empty-name-dropped', 'risk:empty-series-corrupts-registry')),
    'metrics-nonfinite-input-dropped': ('NaN and infinite counter or timing inputs are ignored before storage', ('guard:metrics-nonfinite-input-dropped', 'boundary:closed'), ('guard-broken:metrics-nonfinite-input-dropped', 'risk:nonfinite-metric-poisons-snapshot')),
    'metrics-overflow-keeps-last-finite': ('counter accumulation stores an update only while the accumulated value remains finite', ('guard:metrics-overflow-keeps-last-finite', 'boundary:closed'), ('guard-broken:metrics-overflow-keeps-last-finite', 'risk:counter-becomes-infinite')),
    'metrics-series-cap-no-eviction': ('new counter series are admitted only below the cap without evicting existing series', ('guard:metrics-series-cap-no-eviction', 'boundary:closed'), ('guard-broken:metrics-series-cap-no-eviction', 'risk:attacker-evicts-legitimate-series')),
    'metrics-timing-samples-bounded': ('each timing series uses a bounded deque of samples', ('guard:metrics-timing-samples-bounded', 'boundary:closed'), ('guard-broken:metrics-timing-samples-bounded', 'risk:timing-memory-unbounded')),
    'broadcast-batch-error-failclosed': ('a batch authorizer exception marks every target unauthorized for that broadcast', ('guard:broadcast-batch-error-failclosed', 'boundary:closed'), ('guard-broken:broadcast-batch-error-failclosed', 'risk:batch-error-broadcasts-to-removed-member')),
    'broadcast-live-individual-check': ('without a batch authorizer each websocket fanout performs a live individual authorization check', ('guard:broadcast-live-individual-check', 'boundary:closed'), ('guard-broken:broadcast-live-individual-check', 'risk:stale-member-receives-frame')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model69[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 126A production boundary",
    )
