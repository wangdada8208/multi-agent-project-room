"""Model 77 — backend A2A wakeup egress and workstream serialization boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave134a-backend-a2a-workstream-wakeup-boundary"

CASE_ORDER = (
    "workstream-short-text-secret-credential-rejected",
    "workstream-projection-updated-clamps-activity",
    "workstream-heartbeat-ordering-positive-bound",
    "wakeup-non-postgres-null",
    "wakeup-loop-local-bus-cache",
    "wakeup-unsubscribe-bounded-shielded",
    "sweeper-start-single-named-task",
    "sweeper-stop-clear-cancel-gather",
    "taskstore-queued-folds-submitted",
    "taskstore-create-initial-target-one-commit",
    "taskstore-delete-cancels-not-erases",
    "taskstore-sdk-artifact-ids-stable",
    "room-executor-text-parts-only-newline",
    "room-executor-failure-details-suppressed",
    "room-executor-unknown-state-submitted-closed",
    "workstream-wire-v1-ordering-pair-fingerprint",
    "workstream-wire-canonical-json",
    "workstream-parse-invalid-null",
    "workstream-projection-secret-seat-fallback",
    "workstream-blocker-only-blocked",
    "http-exception-status-preserved-before-fallback",
    "send-write-postgres-serializes-room-permissions",
    "idempotent-create-revalidates-write-access",
    "rpc-json-depth-escape-before-parse",
    "agent-card-site-local-ipv6-rejected",
    "agent-card-egress-identity-no-compression",
    "rate-limit-admission-result-closed",
    "delivery-requires-active-agent-and-owner",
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
    "workstream-short-text-secret-credential-rejected": ("workstream short text is normalized length-capped and rejected when it carries credential-shaped content", ("guard:workstream-short-text-secret-credential-rejected", "boundary:closed"), ("guard-broken:workstream-short-text-secret-credential-rejected", "risk:workstream-short-text-secret-credential-rejected-boundary-broken")),
    "workstream-projection-updated-clamps-activity": ("workstream projection clamps heartbeat freshness forward to the latest room activity timestamp", ("guard:workstream-projection-updated-clamps-activity", "boundary:closed"), ("guard-broken:workstream-projection-updated-clamps-activity", "risk:workstream-projection-updated-clamps-activity-boundary-broken")),
    "workstream-heartbeat-ordering-positive-bound": ("workstream heartbeat ordering values are exact positive integers bounded by the shared maximum", ("guard:workstream-heartbeat-ordering-positive-bound", "boundary:closed"), ("guard-broken:workstream-heartbeat-ordering-positive-bound", "risk:workstream-heartbeat-ordering-positive-bound-boundary-broken")),
    "wakeup-non-postgres-null": ("missing malformed or non-PostgreSQL database URLs use the null wakeup subscription", ("guard:wakeup-non-postgres-null", "boundary:closed"), ("guard-broken:wakeup-non-postgres-null", "risk:wakeup-non-postgres-null-boundary-broken")),
    "wakeup-loop-local-bus-cache": ("A2A wakeup buses are cached per running event loop in a weak-key map", ("guard:wakeup-loop-local-bus-cache", "boundary:closed"), ("guard-broken:wakeup-loop-local-bus-cache", "risk:wakeup-loop-local-bus-cache-boundary-broken")),
    "wakeup-unsubscribe-bounded-shielded": ("wakeup subscriptions unsubscribe through a bounded shielded finally path and log only a fixed failure message", ("guard:wakeup-unsubscribe-bounded-shielded", "boundary:closed"), ("guard-broken:wakeup-unsubscribe-bounded-shielded", "risk:wakeup-unsubscribe-bounded-shielded-boundary-broken")),
    "sweeper-start-single-named-task": ("the SSE quota sweeper starts only one named asyncio task", ("guard:sweeper-start-single-named-task", "boundary:closed"), ("guard-broken:sweeper-start-single-named-task", "risk:sweeper-start-single-named-task-boundary-broken")),
    "sweeper-stop-clear-cancel-gather": ("stopping the SSE quota sweeper clears its reference before cancellation-safe gather", ("guard:sweeper-stop-clear-cancel-gather", "boundary:closed"), ("guard-broken:sweeper-stop-clear-cancel-gather", "risk:sweeper-stop-clear-cancel-gather-boundary-broken")),
    "taskstore-queued-folds-submitted": ("the SQL TaskStore folds SDK queued state into the closed submitted state", ("guard:taskstore-queued-folds-submitted", "boundary:closed"), ("guard-broken:taskstore-queued-folds-submitted", "risk:taskstore-queued-folds-submitted-boundary-broken")),
    "taskstore-create-initial-target-one-commit": ("new SDK tasks are created submitted then transitioned to the target state before one commit", ("guard:taskstore-create-initial-target-one-commit", "boundary:closed"), ("guard-broken:taskstore-create-initial-target-one-commit", "risk:taskstore-create-initial-target-one-commit-boundary-broken")),
    "taskstore-delete-cancels-not-erases": ("TaskStore delete is a committed cancellation transition rather than row erasure", ("guard:taskstore-delete-cancels-not-erases", "boundary:closed"), ("guard-broken:taskstore-delete-cancels-not-erases", "risk:taskstore-delete-cancels-not-erases-boundary-broken")),
    "taskstore-sdk-artifact-ids-stable": ("SQL artifacts exposed through the SDK receive stable task-id plus index identities", ("guard:taskstore-sdk-artifact-ids-stable", "boundary:closed"), ("guard-broken:taskstore-sdk-artifact-ids-stable", "risk:taskstore-sdk-artifact-ids-stable-boundary-broken")),
    "room-executor-text-parts-only-newline": ("the room executor derives the query only from text parts joined by newlines", ("guard:room-executor-text-parts-only-newline", "boundary:closed"), ("guard-broken:room-executor-text-parts-only-newline", "risk:room-executor-text-parts-only-newline-boundary-broken")),
    "room-executor-failure-details-suppressed": ("room task submission failure suppresses exception details and emits fixed failure text", ("guard:room-executor-failure-details-suppressed", "boundary:closed"), ("guard-broken:room-executor-failure-details-suppressed", "risk:room-executor-failure-details-suppressed-boundary-broken")),
    "room-executor-unknown-state-submitted-closed": ("unknown room task states collapse to the closed submitted SDK state", ("guard:room-executor-unknown-state-submitted-closed", "boundary:closed"), ("guard-broken:room-executor-unknown-state-submitted-closed", "risk:room-executor-unknown-state-submitted-closed-boundary-broken")),
    "workstream-wire-v1-ordering-pair-fingerprint": ("stored workstream wire records are version one strict records with paired ordering and exact SHA-256 fingerprints", ("guard:workstream-wire-v1-ordering-pair-fingerprint", "boundary:closed"), ("guard-broken:workstream-wire-v1-ordering-pair-fingerprint", "risk:workstream-wire-v1-ordering-pair-fingerprint-boundary-broken")),
    "workstream-wire-canonical-json": ("stored workstream metadata serializes as canonical sorted compact UTF-8 JSON without null fields", ("guard:workstream-wire-canonical-json", "boundary:closed"), ("guard-broken:workstream-wire-canonical-json", "risk:workstream-wire-canonical-json-boundary-broken")),
    "workstream-parse-invalid-null": ("malformed non-string non-object or schema-invalid stored workstream bytes parse to None", ("guard:workstream-parse-invalid-null", "boundary:closed"), ("guard-broken:workstream-parse-invalid-null", "risk:workstream-parse-invalid-null-boundary-broken")),
    "workstream-projection-secret-seat-fallback": ("secret-like or invisible seat names are replaced by the fixed Assistant label in workstream projection", ("guard:workstream-projection-secret-seat-fallback", "boundary:closed"), ("guard-broken:workstream-projection-secret-seat-fallback", "risk:workstream-projection-secret-seat-fallback-boundary-broken")),
    "workstream-blocker-only-blocked": ("a workstream blocker hint is valid only while the heartbeat state is blocked", ("guard:workstream-blocker-only-blocked", "boundary:closed"), ("guard-broken:workstream-blocker-only-blocked", "risk:workstream-blocker-only-blocked-boundary-broken")),
    "http-exception-status-preserved-before-fallback": ("A2A REST HTTPException payloads preserve the application status code status and message before upstream fallback", ("guard:http-exception-status-preserved-before-fallback", "boundary:closed"), ("guard-broken:http-exception-status-preserved-before-fallback", "risk:http-exception-status-preserved-before-fallback-boundary-broken")),
    "send-write-postgres-serializes-room-permissions": ("PostgreSQL write sends row-lock the room and sender target and owner permission records before task creation", ("guard:send-write-postgres-serializes-room-permissions", "boundary:closed"), ("guard-broken:send-write-postgres-serializes-room-permissions", "risk:send-write-postgres-serializes-room-permissions-boundary-broken")),
    "idempotent-create-revalidates-write-access": ("idempotent task creation re-authenticates and reruns the write access check immediately before create_task", ("guard:idempotent-create-revalidates-write-access", "boundary:closed"), ("guard-broken:idempotent-create-revalidates-write-access", "risk:idempotent-create-revalidates-write-access-boundary-broken")),
    "rpc-json-depth-escape-before-parse": ("RPC JSON depth and forbidden Unicode escape gates run before parsing and recursion failures use the closed parse error", ("guard:rpc-json-depth-escape-before-parse", "boundary:closed"), ("guard-broken:rpc-json-depth-escape-before-parse", "risk:rpc-json-depth-escape-before-parse-boundary-broken")),
    "agent-card-site-local-ipv6-rejected": ("agent card validation rejects the deprecated site-local IPv6 network before generic network categories", ("guard:agent-card-site-local-ipv6-rejected", "boundary:closed"), ("guard-broken:agent-card-site-local-ipv6-rejected", "risk:agent-card-site-local-ipv6-rejected-boundary-broken")),
    "agent-card-egress-identity-no-compression": ("pinned agent egress strips caller host and encoding control forces identity and rejects compressed responses", ("guard:agent-card-egress-identity-no-compression", "boundary:closed"), ("guard-broken:agent-card-egress-identity-no-compression", "risk:agent-card-egress-identity-no-compression-boundary-broken")),
    "rate-limit-admission-result-closed": ("fallback rate-limit admission accepts only integer zero one or two and treats every other result as an error", ("guard:rate-limit-admission-result-closed", "boundary:closed"), ("guard-broken:rate-limit-admission-result-closed", "risk:rate-limit-admission-result-closed-boundary-broken")),
    "delivery-requires-active-agent-and-owner": ("delivery validation requires an active target agent and an active bound owner in addition to permission shape", ("guard:delivery-requires-active-agent-and-owner", "boundary:closed"), ("guard-broken:delivery-requires-active-agent-and-owner", "risk:delivery-requires-active-agent-and-owner-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model77[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 134A backend A2A wakeup egress and workstream boundary",
    )
