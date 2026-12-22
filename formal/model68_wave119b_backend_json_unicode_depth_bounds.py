"""Model 68 — Wave 119B backend bounded JSON depth, byte, and Unicode boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave119b-backend-json-unicode-depth-boundary'

CASE_ORDER = ('json-depth-cap-32-exact', 'http-body-cap-1mib-exact', 'lexical-scan-before-parser-allocation', 'strings-do-not-count-brackets', 'escape-keeps-quote-inside-string', 'open-close-depth-tracking-clamped', 'over-limit-short-circuits-true', 'slash-parity-distinguishes-literal-escape', 'nul-escape-rejected', 'high-surrogate-requires-adjacent-low', 'valid-surrogate-pair-consumed-together', 'lone-low-surrogate-rejected', 'http-json-content-type-normalized', 'http-chunk-total-before-replay', 'http-overlimit-empty-buffer-no-replay', 'http-overlimit-413-before-parse', 'http-depth-400-before-parser', 'http-forbidden-unicode-422-before-route', 'http-chunk-replay-order-preserved', 'a2a-user-injection-signature-gated', 'ws-depth-32-before-json-parse', 'ws-forbidden-escape-invalid-frame', 'a2a-streaming-cap-before-parse', 'a2a-depth-before-json-parse', 'a2a-invalid-json-client-error')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'json-depth-cap-32-exact': ('the shared lexical JSON nesting ceiling is exactly thirty-two', ('max-depth:32', 'closed-constant'), ('max-depth!=32', 'deep-parser-input-admitted')),
    'http-body-cap-1mib-exact': ('the shared HTTP JSON byte ceiling is exactly one mebibyte', ('max-http-json:1048576', 'closed-constant'), ('larger-or-missing-cap', 'oversized-body-admitted')),
    'lexical-scan-before-parser-allocation': ('JSON depth is scanned lexically before any parsed object can be allocated', ('byte-scan', 'no-parser-allocation'), ('parser-first', 'deep-object-allocated')),
    'strings-do-not-count-brackets': ('braces and brackets inside JSON strings do not affect nesting depth', ('in-string', 'bracket-ignored'), ('string-bracket-counted', 'valid-payload-rejected-or-depth-bypassed')),
    'escape-keeps-quote-inside-string': ('a backslash escape keeps the following quote inside the string scanner state', ('escaped-quote', 'string-state-preserved'), ('escape-ignored', 'string-state-corrupt')),
    'open-close-depth-tracking-clamped': ('object and array opens increment depth while closes never drive it below zero', ('open-increments', 'close-clamped-at-zero'), ('unbalanced-close-negative', 'depth-accounting-corrupt')),
    'over-limit-short-circuits-true': ('crossing the depth ceiling returns rejection immediately without scanning-dependent ambiguity', ('depth>limit', 'immediate-true'), ('depth>limit', 'scan-continues-as-valid')),
    'slash-parity-distinguishes-literal-escape': ('unicode escape validation distinguishes real escapes from literal backslash-u text by slash parity', ('slash-parity-counted', 'literal-escape-preserved'), ('parity-ignored', 'literal-text-or-real-escape-confused')),
    'nul-escape-rejected': ('an actual unicode-zero escape is forbidden before JSON parsing', ('escape-u0000', 'rejected'), ('escape-u0000', 'decoded-nul-admitted')),
    'high-surrogate-requires-adjacent-low': ('a high surrogate escape is valid only with an immediately adjacent low surrogate escape', ('high+adjacent-low-required', 'otherwise-rejected'), ('high-alone-or-separated', 'invalid-unicode-admitted')),
    'valid-surrogate-pair-consumed-together': ('a valid surrogate pair is consumed as one atomic Unicode scalar pair', ('pair-consumed:2-escapes', 'scan-continues-after-pair'), ('low-half-rechecked-alone', 'valid-emoji-rejected')),
    'lone-low-surrogate-rejected': ('a low surrogate escape without a preceding high surrogate is forbidden', ('lone-low-surrogate', 'rejected'), ('lone-low-surrogate', 'invalid-unicode-admitted')),
    'http-json-content-type-normalized': ('HTTP JSON detection normalizes case whitespace and parameters and accepts application/json or +json', ('content-type-normalized', 'json-family-recognized'), ('parameters-or-case-confuse-boundary', 'json-body-unscreened')),
    'http-chunk-total-before-replay': ('HTTP chunk sizes are totaled across the streamed body before any downstream replay', ('every-chunk-counted', 'total-before-replay'), ('first-chunk-only', 'split-body-bypasses-cap')),
    'http-overlimit-empty-buffer-no-replay': ('an over-limit HTTP body returns an empty buffer so no partial chunk can replay downstream', ('too-large', 'empty-buffer-no-replay'), ('too-large', 'partial-buffer-replayed')),
    'http-overlimit-413-before-parse': ('an over-cap HTTP JSON body receives 413 before JSON parsing or route handling', ('too-large', '413-before-parse'), ('too-large', 'parser-or-route-reached')),
    'http-depth-400-before-parser': ('an over-deep HTTP JSON body receives a 400 client error before parser recursion', ('depth>32', '400-before-parser'), ('depth>32', 'parser-recursion-or-500')),
    'http-forbidden-unicode-422-before-route': ('forbidden escaped NUL or surrogate input receives 422 before route handling', ('forbidden-unicode', '422-before-route'), ('forbidden-unicode', 'route-or-database-reached')),
    'http-chunk-replay-order-preserved': ('accepted buffered HTTP chunks replay to the downstream ASGI app in exact original order', ('position-indexed', 'original-order-replayed'), ('unordered-or-dropped-chunk', 'route-sees-corrupt-body')),
    'a2a-user-injection-signature-gated': ('the authenticated user is passed only to dialogue handlers whose signature explicitly accepts user', ('signature-inspected', 'user-only-when-declared'), ('user-always-injected', 'handler-receives-unrequested-identity')),
    'ws-depth-32-before-json-parse': ('websocket JSON depth is lexically bounded at thirty-two before json.loads', ('ws-depth>32', 'invalid-frame-before-parser'), ('ws-depth-unbounded', 'parser-recursion-or-500')),
    'ws-forbidden-escape-invalid-frame': ('websocket escaped NUL and isolated surrogate input fail closed as invalid_frame', ('forbidden-escape', 'invalid_frame'), ('forbidden-escape', 'json-value-accepted')),
    'a2a-streaming-cap-before-parse': ('the A2A dialogue endpoint rejects streaming bodies over its byte cap before parsing', ('chunks>65536', '413-before-parse'), ('full-body-parse-first', 'oversized-rpc-allocated')),
    'a2a-depth-before-json-parse': ('the A2A dialogue endpoint rejects over-deep JSON before json.loads', ('rpc-depth>32', '400-before-parser'), ('rpc-depth-unbounded', 'parser-recursion-or-500')),
    'a2a-invalid-json-client-error': ('malformed or recursively invalid A2A JSON is a client error rather than a server failure', ('invalid-json', '400-from-none'), ('invalid-json', '500-or-internal-detail')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model68[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 125A production boundary",
    )
