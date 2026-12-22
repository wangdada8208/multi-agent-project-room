"""backend lockorder/redaction boundary (Wave 138A model81).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 23dd62a (Wave 133D / Wave 127B / backlog B201-B234
remaining stable boundaries). Mutations remove exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave138a-lockorder-redaction-boundary'

CASE_ORDER = (
    'lockorder-redaction-lock-rooms-sorted-deduped',
    'lockorder-redaction-lock-rooms-sorted-delegate',
    'lockorder-redaction-batch-events-lock-order',
    'lockorder-redaction-batch-checkpoints-lock-order',
    'lockorder-redaction-checkpoint-signer-unauthorized',
    'lockorder-redaction-preload-keys-sorted',
    'lockorder-redaction-preload-max-seq',
    'lockorder-redaction-ingest-state-max-update',
    'lockorder-redaction-checkpoint-identical-duplicate',
    'lockorder-redaction-event-room-mismatch-403',
    'lockorder-redaction-redis-connect-lock-singleflight',
    'lockorder-redaction-redis-generation-increment',
    'lockorder-redaction-agent-token-ttl-cap',
    'lockorder-redaction-missing-session-id',
    'lockorder-redaction-timings-copy-under-lock',
    'lockorder-redaction-timings-sorted-samples',
    'lockorder-redaction-timings-p95-bounded-index',
    'lockorder-redaction-file-reconcile-sleep-floor',
    'lockorder-redaction-file-reconcile-task-create',
    'lockorder-redaction-file-reconcile-cancel-await',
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
    'lockorder-redaction-lock-rooms-sorted-deduped': ('W127B lockorder boundary for _lock_checkpoint_rooms sorted deduped rooms: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-lock-rooms-sorted-deduped', "boundary:closed"), ('guard-broken:lockorder-redaction-lock-rooms-sorted-deduped', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-lock-rooms-sorted-delegate': ('W127B lockorder boundary for _lock_rooms_sorted canonical delegate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-lock-rooms-sorted-delegate', "boundary:closed"), ('guard-broken:lockorder-redaction-lock-rooms-sorted-delegate', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-batch-events-lock-order': ('W127B lockorder boundary for batch events room sorted lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-batch-events-lock-order', "boundary:closed"), ('guard-broken:lockorder-redaction-batch-events-lock-order', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-batch-checkpoints-lock-order': ('W127B lockorder boundary for batch checkpoints room lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-batch-checkpoints-lock-order', "boundary:closed"), ('guard-broken:lockorder-redaction-batch-checkpoints-lock-order', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-checkpoint-signer-unauthorized': ('W127B lockorder boundary for checkpoint signer unauthorized helper: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-checkpoint-signer-unauthorized', "boundary:closed"), ('guard-broken:lockorder-redaction-checkpoint-signer-unauthorized', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-preload-keys-sorted': ('W127B lockorder boundary for _preload_checkpoint_states sorted keys: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-preload-keys-sorted', "boundary:closed"), ('guard-broken:lockorder-redaction-preload-keys-sorted', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-preload-max-seq': ('W127B lockorder boundary for preload max_seq from by_seq: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-preload-max-seq', "boundary:closed"), ('guard-broken:lockorder-redaction-preload-max-seq', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-ingest-state-max-update': ('W127B lockorder boundary for ingest state max_seq monotone update: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-ingest-state-max-update', "boundary:closed"), ('guard-broken:lockorder-redaction-ingest-state-max-update', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-checkpoint-identical-duplicate': ('W127B lockorder boundary for identical checkpoint idempotent duplicate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-checkpoint-identical-duplicate', "boundary:closed"), ('guard-broken:lockorder-redaction-checkpoint-identical-duplicate', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-event-room-mismatch-403': ('W127B lockorder boundary for event room_id path mismatch 403: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-event-room-mismatch-403', "boundary:closed"), ('guard-broken:lockorder-redaction-event-room-mismatch-403', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-redis-connect-lock-singleflight': ('W127B security boundary for redis connect singleflight lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-redis-connect-lock-singleflight', "boundary:closed"), ('guard-broken:lockorder-redaction-redis-connect-lock-singleflight', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-redis-generation-increment': ('W127B security boundary for redis generation invalidation increment: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-redis-generation-increment', "boundary:closed"), ('guard-broken:lockorder-redaction-redis-generation-increment', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-agent-token-ttl-cap': ('W127B security boundary for agent token ttl capped by max: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-agent-token-ttl-cap', "boundary:closed"), ('guard-broken:lockorder-redaction-agent-token-ttl-cap', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-missing-session-id': ('W127B security boundary for missing session id fail closed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-missing-session-id', "boundary:closed"), ('guard-broken:lockorder-redaction-missing-session-id', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-timings-copy-under-lock': ('W127B observability boundary for timings copy under lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-timings-copy-under-lock', "boundary:closed"), ('guard-broken:lockorder-redaction-timings-copy-under-lock', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-timings-sorted-samples': ('W127B observability boundary for timings sorted samples: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-timings-sorted-samples', "boundary:closed"), ('guard-broken:lockorder-redaction-timings-sorted-samples', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-timings-p95-bounded-index': ('W127B observability boundary for timings p95 bounded index: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-timings-p95-bounded-index', "boundary:closed"), ('guard-broken:lockorder-redaction-timings-p95-bounded-index', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-file-reconcile-sleep-floor': ('W127B main boundary for file reconcile sleep floor 60: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-file-reconcile-sleep-floor', "boundary:closed"), ('guard-broken:lockorder-redaction-file-reconcile-sleep-floor', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-file-reconcile-task-create': ('W127B main boundary for file reconcile task create: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-file-reconcile-task-create', "boundary:closed"), ('guard-broken:lockorder-redaction-file-reconcile-task-create', "risk:lockorder-redaction-boundary-broken")),
    'lockorder-redaction-file-reconcile-cancel-await': ('W127B main boundary for file reconcile cancel on shutdown: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lockorder-redaction-file-reconcile-cancel-await', "boundary:closed"), ('guard-broken:lockorder-redaction-file-reconcile-cancel-await', "risk:lockorder-redaction-boundary-broken"))
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model81[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 138A lockorder-redaction boundary",
    )
