"""Model 72 — backend activity checkpoint and attachment schema boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave122b-backend-activity-attachment-schema-boundary'

CASE_ORDER = ('activity-id-control-rejected', 'activity-room-id-control-rejected', 'activity-actor-id-control-rejected', 'activity-kind-control-rejected', 'activity-app-control-rejected', 'activity-status-control-rejected', 'activity-subject-id-control-rejected', 'checkpoint-room-id-control-rejected', 'checkpoint-stream-id-control-rejected', 'stream-seq-postgres-int-bounded', 'checkpoint-head-seq-postgres-int-bounded', 'checkpoint-entry-count-postgres-int-bounded', 'head-hash-lowercase-64hex', 'signer-eip-address-exact', 'signature-65byte-hex-exact', 'signed-created-at-verbatim-string', 'same-head-entry-count-conflict', 'same-head-timestamp-conflict', 'checkpoint-room-locks-sorted-deduplicated', 'stored-name-full-uuid-nonce')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'activity-id-control-rejected': ('activity event ids reject Unicode control text', ('guard:activity-id-control-rejected', 'boundary:closed'), ('guard-broken:activity-id-control-rejected', 'risk:activity-id-control-rejected-boundary-broken')),
    'activity-room-id-control-rejected': ('activity event room ids reject Unicode control text', ('guard:activity-room-id-control-rejected', 'boundary:closed'), ('guard-broken:activity-room-id-control-rejected', 'risk:activity-room-id-control-rejected-boundary-broken')),
    'activity-actor-id-control-rejected': ('activity event actor ids reject Unicode control text', ('guard:activity-actor-id-control-rejected', 'boundary:closed'), ('guard-broken:activity-actor-id-control-rejected', 'risk:activity-actor-id-control-rejected-boundary-broken')),
    'activity-kind-control-rejected': ('activity event kinds reject Unicode control text', ('guard:activity-kind-control-rejected', 'boundary:closed'), ('guard-broken:activity-kind-control-rejected', 'risk:activity-kind-control-rejected-boundary-broken')),
    'activity-app-control-rejected': ('activity event app metadata rejects Unicode control text', ('guard:activity-app-control-rejected', 'boundary:closed'), ('guard-broken:activity-app-control-rejected', 'risk:activity-app-control-rejected-boundary-broken')),
    'activity-status-control-rejected': ('activity event status metadata rejects Unicode control text', ('guard:activity-status-control-rejected', 'boundary:closed'), ('guard-broken:activity-status-control-rejected', 'risk:activity-status-control-rejected-boundary-broken')),
    'activity-subject-id-control-rejected': ('activity event subject ids reject Unicode control text', ('guard:activity-subject-id-control-rejected', 'boundary:closed'), ('guard-broken:activity-subject-id-control-rejected', 'risk:activity-subject-id-control-rejected-boundary-broken')),
    'checkpoint-room-id-control-rejected': ('checkpoint room ids reject Unicode control text', ('guard:checkpoint-room-id-control-rejected', 'boundary:closed'), ('guard-broken:checkpoint-room-id-control-rejected', 'risk:checkpoint-room-id-control-rejected-boundary-broken')),
    'checkpoint-stream-id-control-rejected': ('checkpoint stream ids reject Unicode control text', ('guard:checkpoint-stream-id-control-rejected', 'boundary:closed'), ('guard-broken:checkpoint-stream-id-control-rejected', 'risk:checkpoint-stream-id-control-rejected-boundary-broken')),
    'stream-seq-postgres-int-bounded': ('activity stream sequences stay inside the PostgreSQL integer range', ('guard:stream-seq-postgres-int-bounded', 'boundary:closed'), ('guard-broken:stream-seq-postgres-int-bounded', 'risk:stream-seq-postgres-int-bounded-boundary-broken')),
    'checkpoint-head-seq-postgres-int-bounded': ('checkpoint head sequences stay inside the PostgreSQL integer range', ('guard:checkpoint-head-seq-postgres-int-bounded', 'boundary:closed'), ('guard-broken:checkpoint-head-seq-postgres-int-bounded', 'risk:checkpoint-head-seq-postgres-int-bounded-boundary-broken')),
    'checkpoint-entry-count-postgres-int-bounded': ('checkpoint entry counts stay inside the PostgreSQL integer range', ('guard:checkpoint-entry-count-postgres-int-bounded', 'boundary:closed'), ('guard-broken:checkpoint-entry-count-postgres-int-bounded', 'risk:checkpoint-entry-count-postgres-int-bounded-boundary-broken')),
    'head-hash-lowercase-64hex': ('checkpoint head hashes are exactly sixty-four lowercase hexadecimal characters', ('guard:head-hash-lowercase-64hex', 'boundary:closed'), ('guard-broken:head-hash-lowercase-64hex', 'risk:head-hash-lowercase-64hex-boundary-broken')),
    'signer-eip-address-exact': ('checkpoint signers are exactly twenty byte zero-x hexadecimal addresses', ('guard:signer-eip-address-exact', 'boundary:closed'), ('guard-broken:signer-eip-address-exact', 'risk:signer-eip-address-exact-boundary-broken')),
    'signature-65byte-hex-exact': ('checkpoint signatures are exactly sixty-five bytes of hexadecimal', ('guard:signature-65byte-hex-exact', 'boundary:closed'), ('guard-broken:signature-65byte-hex-exact', 'risk:signature-65byte-hex-exact-boundary-broken')),
    'signed-created-at-verbatim-string': ('checkpoint created_at remains the verbatim signed string in the canonical payload', ('guard:signed-created-at-verbatim-string', 'boundary:closed'), ('guard-broken:signed-created-at-verbatim-string', 'risk:signed-created-at-verbatim-string-boundary-broken')),
    'same-head-entry-count-conflict': ('the same ledger head cannot be reused with a different entry count', ('guard:same-head-entry-count-conflict', 'boundary:closed'), ('guard-broken:same-head-entry-count-conflict', 'risk:same-head-entry-count-conflict-boundary-broken')),
    'same-head-timestamp-conflict': ('the same ledger head cannot be reused with a different checkpoint timestamp', ('guard:same-head-timestamp-conflict', 'boundary:closed'), ('guard-broken:same-head-timestamp-conflict', 'risk:same-head-timestamp-conflict-boundary-broken')),
    'checkpoint-room-locks-sorted-deduplicated': ('checkpoint ingest locks deduplicated rooms in sorted order before ownership writes', ('guard:checkpoint-room-locks-sorted-deduplicated', 'boundary:closed'), ('guard-broken:checkpoint-room-locks-sorted-deduplicated', 'risk:checkpoint-room-locks-sorted-deduplicated-boundary-broken')),
    'stored-name-full-uuid-nonce': ('stored upload names use the full thirty-two hexadecimal character UUID nonce', ('guard:stored-name-full-uuid-nonce', 'boundary:closed'), ('guard-broken:stored-name-full-uuid-nonce', 'risk:stored-name-full-uuid-nonce-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model72[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 129A production boundary",
    )
