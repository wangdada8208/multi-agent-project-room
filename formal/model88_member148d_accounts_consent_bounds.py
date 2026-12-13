"""Wave 151A model88 member accounts, consent queue, and CLI consent-id bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main dfbb7cb (Wave 148D 80da5d7 member boundary hardening plus Wave 150A PR #451).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave151a-member148d-accounts-consent-boundary'

CASE_ORDER = (
    'accounts-store-cap-exact-8mib',
    'accounts-wrapper-passes-cap-to-secure-reader',
    'accounts-load-enqueued-before-read',
    'accounts-add-enqueued-before-mutation',
    'operation-chain-starts-after-previous',
    'operation-chain-tail-swallows-settlement',
    'load-missing-file-noop',
    'load-json-parse-fail-closed',
    'load-nonarray-fail-closed',
    'load-normalize-every-entry',
    'load-duplicate-id-fail-closed',
    'load-trim-slice-max',
    'load-trim-write-before-memory-swap',
    'add-normalizes-before-write',
    'add-duplicate-before-write',
    'add-capacity-before-write',
    'add-snapshot-before-push-rollback',
    'add-write-error-rethrows-after-rollback',
    'normalize-whitelist-four-fields',
    'account-id-closed-shape',
    'account-service-closed-set',
    'cred-file-closed-basename-json',
    'consent-queue-cap-exact-16mib',
    'consent-wrapper-passes-cap-to-secure-reader',
    'consent-load-malformed-json-fail-closed',
    'consent-load-nonarray-fail-closed',
    'consent-load-normalization-mismatch-fail-closed',
    'consent-load-over-1000-fail-closed',
    'consent-load-duplicate-request-id-fail-closed',
    'consent-load-corruption-gates-before-memory-swap',
    'consent-load-bounded-read-before-parse',
    'consent-resend-count-normalization-bounded-0-10',
    'approve-conflicting-id-rejected-before-network',
    'deny-conflicting-id-rejected-before-network',
    'approve-over64-or-control-id-rejected-before-network',
    'deny-over64-or-control-id-rejected-before-network',
    'consent-empty-id-required-after-shape-validation',
    'approve-id-encoded-owner-post-only-after-validation',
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
    'accounts-store-cap-exact-8mib': ('W151A model88 boundary for the accounts store read cap is exactly eight MiB: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:accounts-store-cap-exact-8mib', 'boundary:closed'), ('guard-broken:accounts-store-cap-exact-8mib', 'risk:boundary-broken')),
    'accounts-wrapper-passes-cap-to-secure-reader': ('W151A model88 boundary for the accounts wrapper passes the eight MiB cap into the no-follow state-file reader: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:accounts-wrapper-passes-cap-to-secure-reader', 'boundary:closed'), ('guard-broken:accounts-wrapper-passes-cap-to-secure-reader', 'risk:boundary-broken')),
    'accounts-load-enqueued-before-read': ('W151A model88 boundary for account loading enters the same serial operation chain before reading the persisted store: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:accounts-load-enqueued-before-read', 'boundary:closed'), ('guard-broken:accounts-load-enqueued-before-read', 'risk:boundary-broken')),
    'accounts-add-enqueued-before-mutation': ('W151A model88 boundary for account addition enters the same serial operation chain before validating or mutating memory: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:accounts-add-enqueued-before-mutation', 'boundary:closed'), ('guard-broken:accounts-add-enqueued-before-mutation', 'risk:boundary-broken')),
    'operation-chain-starts-after-previous': ('W151A model88 boundary for each account operation starts only after the previously chained operation settles: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:operation-chain-starts-after-previous', 'boundary:closed'), ('guard-broken:operation-chain-starts-after-previous', 'risk:boundary-broken')),
    'operation-chain-tail-swallows-settlement': ('W151A model88 boundary for the shared account operation tail swallows fulfillment and rejection so one failure cannot deadlock later operations: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:operation-chain-tail-swallows-settlement', 'boundary:closed'), ('guard-broken:operation-chain-tail-swallows-settlement', 'risk:boundary-broken')),
    'load-missing-file-noop': ('W151A model88 boundary for a missing accounts file is an empty load rather than a rewrite or fabricated entry: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-missing-file-noop', 'boundary:closed'), ('guard-broken:load-missing-file-noop', 'risk:boundary-broken')),
    'load-json-parse-fail-closed': ('W151A model88 boundary for malformed accounts JSON fails closed instead of loading partial data: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-json-parse-fail-closed', 'boundary:closed'), ('guard-broken:load-json-parse-fail-closed', 'risk:boundary-broken')),
    'load-nonarray-fail-closed': ('W151A model88 boundary for a non-array accounts JSON document fails closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-nonarray-fail-closed', 'boundary:closed'), ('guard-broken:load-nonarray-fail-closed', 'risk:boundary-broken')),
    'load-normalize-every-entry': ('W151A model88 boundary for every persisted account entry must normalize or the whole load fails closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-normalize-every-entry', 'boundary:closed'), ('guard-broken:load-normalize-every-entry', 'risk:boundary-broken')),
    'load-duplicate-id-fail-closed': ('W151A model88 boundary for duplicate persisted account ids fail the whole load closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-duplicate-id-fail-closed', 'boundary:closed'), ('guard-broken:load-duplicate-id-fail-closed', 'risk:boundary-broken')),
    'load-trim-slice-max': ('W151A model88 boundary for oversized valid account history is trimmed to the trailing maxAccounts slice: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-trim-slice-max', 'boundary:closed'), ('guard-broken:load-trim-slice-max', 'risk:boundary-broken')),
    'load-trim-write-before-memory-swap': ('W151A model88 boundary for trim recovery is persisted before the in-memory account list is replaced: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:load-trim-write-before-memory-swap', 'boundary:closed'), ('guard-broken:load-trim-write-before-memory-swap', 'risk:boundary-broken')),
    'add-normalizes-before-write': ('W151A model88 boundary for account addition normalizes input before duplicate capacity or persistence decisions: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:add-normalizes-before-write', 'boundary:closed'), ('guard-broken:add-normalizes-before-write', 'risk:boundary-broken')),
    'add-duplicate-before-write': ('W151A model88 boundary for duplicate account ids return before any persistence write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:add-duplicate-before-write', 'boundary:closed'), ('guard-broken:add-duplicate-before-write', 'risk:boundary-broken')),
    'add-capacity-before-write': ('W151A model88 boundary for a full account store returns before any persistence write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:add-capacity-before-write', 'boundary:closed'), ('guard-broken:add-capacity-before-write', 'risk:boundary-broken')),
    'add-snapshot-before-push-rollback': ('W151A model88 boundary for account addition snapshots prior memory before mutation and restores it in the write-failure path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:add-snapshot-before-push-rollback', 'boundary:closed'), ('guard-broken:add-snapshot-before-push-rollback', 'risk:boundary-broken')),
    'add-write-error-rethrows-after-rollback': ('W151A model88 boundary for account addition rethrows persistence errors after restoring the prior in-memory list: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:add-write-error-rethrows-after-rollback', 'boundary:closed'), ('guard-broken:add-write-error-rethrows-after-rollback', 'risk:boundary-broken')),
    'normalize-whitelist-four-fields': ('W151A model88 boundary for account normalization returns only id service label and cred_path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:normalize-whitelist-four-fields', 'boundary:closed'), ('guard-broken:normalize-whitelist-four-fields', 'risk:boundary-broken')),
    'account-id-closed-shape': ('W151A model88 boundary for account ids are limited to the closed one-through-sixty-four alphanumeric dot underscore dash shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:account-id-closed-shape', 'boundary:closed'), ('guard-broken:account-id-closed-shape', 'risk:boundary-broken')),
    'account-service-closed-set': ('W151A model88 boundary for account services are limited to gmail and google_calendar: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:account-service-closed-set', 'boundary:closed'), ('guard-broken:account-service-closed-set', 'risk:boundary-broken')),
    'cred-file-closed-basename-json': ('W151A model88 boundary for credential paths are limited to one-through-one-hundred-twenty-eight character basename-shaped json filenames: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cred-file-closed-basename-json', 'boundary:closed'), ('guard-broken:cred-file-closed-basename-json', 'risk:boundary-broken')),
    'consent-queue-cap-exact-16mib': ('W151A model88 boundary for the consent queue read cap is exactly sixteen MiB: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-queue-cap-exact-16mib', 'boundary:closed'), ('guard-broken:consent-queue-cap-exact-16mib', 'risk:boundary-broken')),
    'consent-wrapper-passes-cap-to-secure-reader': ('W151A model88 boundary for the consent queue wrapper passes the sixteen MiB cap into the no-follow state-file reader: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-wrapper-passes-cap-to-secure-reader', 'boundary:closed'), ('guard-broken:consent-wrapper-passes-cap-to-secure-reader', 'risk:boundary-broken')),
    'consent-load-malformed-json-fail-closed': ('W151A model88 boundary for malformed consent queue JSON fails closed instead of loading partial data: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-malformed-json-fail-closed', 'boundary:closed'), ('guard-broken:consent-load-malformed-json-fail-closed', 'risk:boundary-broken')),
    'consent-load-nonarray-fail-closed': ('W151A model88 boundary for a non-array consent queue document fails closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-nonarray-fail-closed', 'boundary:closed'), ('guard-broken:consent-load-nonarray-fail-closed', 'risk:boundary-broken')),
    'consent-load-normalization-mismatch-fail-closed': ('W151A model88 boundary for every persisted consent entry must normalize or the whole load fails closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-normalization-mismatch-fail-closed', 'boundary:closed'), ('guard-broken:consent-load-normalization-mismatch-fail-closed', 'risk:boundary-broken')),
    'consent-load-over-1000-fail-closed': ('W151A model88 boundary for a persisted consent queue over one thousand entries fails closed rather than being truncated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-over-1000-fail-closed', 'boundary:closed'), ('guard-broken:consent-load-over-1000-fail-closed', 'risk:boundary-broken')),
    'consent-load-duplicate-request-id-fail-closed': ('W151A model88 boundary for duplicate persisted consent request ids fail the whole load closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-duplicate-request-id-fail-closed', 'boundary:closed'), ('guard-broken:consent-load-duplicate-request-id-fail-closed', 'risk:boundary-broken')),
    'consent-load-corruption-gates-before-memory-swap': ('W151A model88 boundary for all consent corruption gates complete before the in-memory queue is replaced: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-corruption-gates-before-memory-swap', 'boundary:closed'), ('guard-broken:consent-load-corruption-gates-before-memory-swap', 'risk:boundary-broken')),
    'consent-load-bounded-read-before-parse': ('W151A model88 boundary for the consent queue bounded no-follow read completes before JSON parsing begins: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-load-bounded-read-before-parse', 'boundary:closed'), ('guard-broken:consent-load-bounded-read-before-parse', 'risk:boundary-broken')),
    'consent-resend-count-normalization-bounded-0-10': ('W151A model88 boundary for persisted receipt resend counts normalize only when integer valued between zero and ten: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-resend-count-normalization-bounded-0-10', 'boundary:closed'), ('guard-broken:consent-resend-count-normalization-bounded-0-10', 'risk:boundary-broken')),
    'approve-conflicting-id-rejected-before-network': ('W151A model88 boundary for approve rejects positional and flag consent-id conflicts before any owner API call: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approve-conflicting-id-rejected-before-network', 'boundary:closed'), ('guard-broken:approve-conflicting-id-rejected-before-network', 'risk:boundary-broken')),
    'deny-conflicting-id-rejected-before-network': ('W151A model88 boundary for deny rejects positional and flag consent-id conflicts before any owner API call: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:deny-conflicting-id-rejected-before-network', 'boundary:closed'), ('guard-broken:deny-conflicting-id-rejected-before-network', 'risk:boundary-broken')),
    'approve-over64-or-control-id-rejected-before-network': ('W151A model88 boundary for approve rejects over-sixty-four-character or control-character consent ids before any network work: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approve-over64-or-control-id-rejected-before-network', 'boundary:closed'), ('guard-broken:approve-over64-or-control-id-rejected-before-network', 'risk:boundary-broken')),
    'deny-over64-or-control-id-rejected-before-network': ('W151A model88 boundary for deny rejects over-sixty-four-character or control-character consent ids before any network work: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:deny-over64-or-control-id-rejected-before-network', 'boundary:closed'), ('guard-broken:deny-over64-or-control-id-rejected-before-network', 'risk:boundary-broken')),
    'consent-empty-id-required-after-shape-validation': ('W151A model88 boundary for an empty consent id remains required after the wire-shape rejection and before network work: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:consent-empty-id-required-after-shape-validation', 'boundary:closed'), ('guard-broken:consent-empty-id-required-after-shape-validation', 'risk:boundary-broken')),
    'approve-id-encoded-owner-post-only-after-validation': ('W151A model88 boundary for approve sends only a validated percent-encoded consent id in an owner POST to the loopback API: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approve-id-encoded-owner-post-only-after-validation', 'boundary:closed'), ('guard-broken:approve-id-encoded-owner-post-only-after-validation', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model88[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 151A model88 accounts consent boundary',
    )
