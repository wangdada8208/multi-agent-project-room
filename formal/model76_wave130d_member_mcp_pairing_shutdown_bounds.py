"""Model 76 — Wave 130D member MCP pairing and shutdown boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave133a-member-mcp-pairing-shutdown-boundary"

CASE_ORDER = (
    "approval-read-private-cap-4096",
    "prune-maxfiles-positive-integer",
    "prune-retention-sort-drop-oldest",
    "prune-second-pass-revalidates-before-delete",
    "send-text-bounded-4000",
    "public-error-http200-jsonrpc-shape",
    "host-origin-exact-before-auth",
    "bearer-timing-safe-equal-length-gate",
    "exact-path-post-allow",
    "server-timeouts-bounded",
    "stop-closeall-before-owned-unlink",
    "env-parser-last-assignment-wins",
    "ownership-stores-only-key-digests",
    "rotation-rejects-empty-or-control-inputs",
    "already-rotated-requires-every-present-token-next",
    "explicit-revocation-closed-status-detail-codes",
    "shutdown-idle-before-producer-stops",
    "console-close-before-bounded-cleanup",
    "cleanup-throws-deferred-into-allsettled",
    "removal-stops-before-cloud-credential-cleanup",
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
    "approval-read-private-cap-4096": ("MCP approval reads are private no-follow reads capped at 4096 bytes", ("guard:approval-read-private-cap-4096", "boundary:closed"), ("guard-broken:approval-read-private-cap-4096", "risk:approval-read-private-cap-4096-boundary-broken")),
    "prune-maxfiles-positive-integer": ("MCP approval pruning rejects a non-integer or non-positive retention limit", ("guard:prune-maxfiles-positive-integer", "boundary:closed"), ("guard-broken:prune-maxfiles-positive-integer", "risk:prune-maxfiles-positive-integer-boundary-broken")),
    "prune-retention-sort-drop-oldest": ("MCP approval pruning sorts by expiry then name and keeps only the newest bounded retained set", ("guard:prune-retention-sort-drop-oldest", "boundary:closed"), ("guard-broken:prune-retention-sort-drop-oldest", "risk:prune-retention-sort-drop-oldest-boundary-broken")),
    "prune-second-pass-revalidates-before-delete": ("the second MCP approval pruning pass re-reads each candidate before deleting only entries before the cutoff", ("guard:prune-second-pass-revalidates-before-delete", "boundary:closed"), ("guard-broken:prune-second-pass-revalidates-before-delete", "risk:prune-second-pass-revalidates-before-delete-boundary-broken")),
    "send-text-bounded-4000": ("MCP send text is required and bounded at four thousand characters", ("guard:send-text-bounded-4000", "boundary:closed"), ("guard-broken:send-text-bounded-4000", "risk:send-text-bounded-4000-boundary-broken")),
    "public-error-http200-jsonrpc-shape": ("public MCP preflight errors use HTTP 200 JSON-RPC error envelopes without transport dispatch", ("guard:public-error-http200-jsonrpc-shape", "boundary:closed"), ("guard-broken:public-error-http200-jsonrpc-shape", "risk:public-error-http200-jsonrpc-shape-boundary-broken")),
    "host-origin-exact-before-auth": ("MCP HTTP requests require the exact loopback host and either no origin or the exact same origin before authentication", ("guard:host-origin-exact-before-auth", "boundary:closed"), ("guard-broken:host-origin-exact-before-auth", "risk:host-origin-exact-before-auth-boundary-broken")),
    "bearer-timing-safe-equal-length-gate": ("MCP bearer comparison first requires equal length and then uses timingSafeEqual", ("guard:bearer-timing-safe-equal-length-gate", "boundary:closed"), ("guard-broken:bearer-timing-safe-equal-length-gate", "risk:bearer-timing-safe-equal-length-gate-boundary-broken")),
    "exact-path-post-allow": ("MCP serves only POST /mcp and returns the explicit POST allow header for other methods", ("guard:exact-path-post-allow", "boundary:closed"), ("guard-broken:exact-path-post-allow", "risk:exact-path-post-allow-boundary-broken")),
    "server-timeouts-bounded": ("the local MCP server has finite request and header timeouts", ("guard:server-timeouts-bounded", "boundary:closed"), ("guard-broken:server-timeouts-bounded", "risk:server-timeouts-bounded-boundary-broken")),
    "stop-closeall-before-owned-unlink": ("MCP stop is idempotent closes all sockets and only then removes the owned connection file", ("guard:stop-closeall-before-owned-unlink", "boundary:closed"), ("guard-broken:stop-closeall-before-owned-unlink", "risk:stop-closeall-before-owned-unlink-boundary-broken")),
    "env-parser-last-assignment-wins": ("pairing env parsing makes the last duplicate assignment the effective value", ("guard:env-parser-last-assignment-wins", "boundary:closed"), ("guard-broken:env-parser-last-assignment-wins", "risk:env-parser-last-assignment-wins-boundary-broken")),
    "ownership-stores-only-key-digests": ("pairing ownership records SHA-256 digests of generated keys rather than raw key material", ("guard:ownership-stores-only-key-digests", "boundary:closed"), ("guard-broken:ownership-stores-only-key-digests", "risk:ownership-stores-only-key-digests-boundary-broken")),
    "rotation-rejects-empty-or-control-inputs": ("pairing token rotation rejects empty seat previous or next tokens and control characters before locking", ("guard:rotation-rejects-empty-or-control-inputs", "boundary:closed"), ("guard-broken:rotation-rejects-empty-or-control-inputs", "risk:rotation-rejects-empty-or-control-inputs-boundary-broken")),
    "already-rotated-requires-every-present-token-next": ("the already-rotated outcome requires every present token key to equal the next token", ("guard:already-rotated-requires-every-present-token-next", "boundary:closed"), ("guard-broken:already-rotated-requires-every-present-token-next", "risk:already-rotated-requires-every-present-token-next-boundary-broken")),
    "explicit-revocation-closed-status-detail-codes": ("explicit pairing revocation accepts only 401 or 403 with closed detail strings or revoked/invalidated codes", ("guard:explicit-revocation-closed-status-detail-codes", "boundary:closed"), ("guard-broken:explicit-revocation-closed-status-detail-codes", "risk:explicit-revocation-closed-status-detail-codes-boundary-broken")),
    "shutdown-idle-before-producer-stops": ("member shutdown marks stopping and emits idle before stopping intervals triggers pollers and console input", ("guard:shutdown-idle-before-producer-stops", "boundary:closed"), ("guard-broken:shutdown-idle-before-producer-stops", "risk:shutdown-idle-before-producer-stops-boundary-broken")),
    "console-close-before-bounded-cleanup": ("member shutdown closes the console server and all its connections before bounded cleanup begins waiting", ("guard:console-close-before-bounded-cleanup", "boundary:closed"), ("guard-broken:console-close-before-bounded-cleanup", "risk:console-close-before-bounded-cleanup-boundary-broken")),
    "cleanup-throws-deferred-into-allsettled": ("member cleanup branches defer synchronous throws into promises so all independent cleanup branches settle together", ("guard:cleanup-throws-deferred-into-allsettled", "boundary:closed"), ("guard-broken:cleanup-throws-deferred-into-allsettled", "risk:cleanup-throws-deferred-into-allsettled-boundary-broken")),
    "removal-stops-before-cloud-credential-cleanup": ("cloud seat removal stops the member before local pairing credential cleanup is attempted", ("guard:removal-stops-before-cloud-credential-cleanup", "boundary:closed"), ("guard-broken:removal-stops-before-cloud-credential-cleanup", "risk:removal-stops-before-cloud-credential-cleanup-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model76[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 133A member MCP pairing and shutdown boundary",
    )
