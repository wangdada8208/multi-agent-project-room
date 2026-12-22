"""Model 75 — Wave 129D local MCP tool preflight and connection ownership boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave129d-mcp-tool-connection-boundary'

CASE_ORDER = (
    'body-cap-before-json-parse',
    'tool-schema-map-exact-six-names',
    'reply-approval-uuid-strict-body',
    'ack-cursor-required-nonnegative',
    'wait-timeout-bounded-thirty-seconds',
    'reply-preflight-denied-without-send-capability',
    'unknown-tool-closed-before-schema',
    'arguments-validated-before-transport',
    'batch-scans-every-message-first-error',
    'public-error-id-shape-limited',
    'public-error-codes-closed',
    'preflight-audit-response-before-connect',
    'connection-token-shape-64-hex',
    'connection-url-loopback-mcp-no-extras',
    'live-probe-loopback-port-safe-timeout',
    'published-file-removal-same-dev-ino',
    'live-connection-blocks-stale-retirement',
    'startup-retires-before-token-generation',
    'exclusive-publish-then-identity-required',
    'stop-close-connections-before-owned-unlink',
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
    'body-cap-before-json-parse': ('MCP JSON bodies are byte-capped before concatenation and JSON parsing', ('guard:body-cap-before-json-parse', 'boundary:closed'), ('guard-broken:body-cap-before-json-parse', 'risk:body-cap-before-json-parse-boundary-broken')),
    'tool-schema-map-exact-six-names': ('MCP tool preflight is a closed six-tool argument schema map', ('guard:tool-schema-map-exact-six-names', 'boundary:closed'), ('guard-broken:tool-schema-map-exact-six-names', 'risk:tool-schema-map-exact-six-names-boundary-broken')),
    'reply-approval-uuid-strict-body': ('MCP reply preflight requires a UUID approval inside a strict send body', ('guard:reply-approval-uuid-strict-body', 'boundary:closed'), ('guard-broken:reply-approval-uuid-strict-body', 'risk:reply-approval-uuid-strict-body-boundary-broken')),
    'ack-cursor-required-nonnegative': ('MCP inbox acknowledgement requires a nonnegative integer cursor', ('guard:ack-cursor-required-nonnegative', 'boundary:closed'), ('guard-broken:ack-cursor-required-nonnegative', 'risk:ack-cursor-required-nonnegative-boundary-broken')),
    'wait-timeout-bounded-thirty-seconds': ('MCP wait arguments bound caller-controlled waiting to thirty seconds', ('guard:wait-timeout-bounded-thirty-seconds', 'boundary:closed'), ('guard-broken:wait-timeout-bounded-thirty-seconds', 'risk:wait-timeout-bounded-thirty-seconds-boundary-broken')),
    'reply-preflight-denied-without-send-capability': ('MCP reply calls are denied during preflight when the send capability is absent', ('guard:reply-preflight-denied-without-send-capability', 'boundary:closed'), ('guard-broken:reply-preflight-denied-without-send-capability', 'risk:reply-preflight-denied-without-send-capability-boundary-broken')),
    'unknown-tool-closed-before-schema': ('MCP preflight rejects tool names outside the closed schema map', ('guard:unknown-tool-closed-before-schema', 'boundary:closed'), ('guard-broken:unknown-tool-closed-before-schema', 'risk:unknown-tool-closed-before-schema-boundary-broken')),
    'arguments-validated-before-transport': ('MCP tool arguments must parse their exact schema before transport dispatch', ('guard:arguments-validated-before-transport', 'boundary:closed'), ('guard-broken:arguments-validated-before-transport', 'risk:arguments-validated-before-transport-boundary-broken')),
    'batch-scans-every-message-first-error': ('MCP batch preflight normalizes singleton input and scans every message before dispatch', ('guard:batch-scans-every-message-first-error', 'boundary:closed'), ('guard-broken:batch-scans-every-message-first-error', 'risk:batch-scans-every-message-first-error-boundary-broken')),
    'public-error-id-shape-limited': ('MCP public errors echo only string integer or null JSON-RPC ids', ('guard:public-error-id-shape-limited', 'boundary:closed'), ('guard-broken:public-error-id-shape-limited', 'risk:public-error-id-shape-limited-boundary-broken')),
    'public-error-codes-closed': ('MCP public preflight errors use only the closed JSON-RPC method and parameter codes', ('guard:public-error-codes-closed', 'boundary:closed'), ('guard-broken:public-error-codes-closed', 'risk:public-error-codes-closed-boundary-broken')),
    'preflight-audit-response-before-connect': ('MCP preflight failure is audited and returned before the transport connects', ('guard:preflight-audit-response-before-connect', 'boundary:closed'), ('guard-broken:preflight-audit-response-before-connect', 'risk:preflight-audit-response-before-connect-boundary-broken')),
    'connection-token-shape-64-hex': ('stored MCP connection tokens must be exactly sixty-four lowercase hex characters', ('guard:connection-token-shape-64-hex', 'boundary:closed'), ('guard-broken:connection-token-shape-64-hex', 'risk:connection-token-shape-64-hex-boundary-broken')),
    'connection-url-loopback-mcp-no-extras': ('stored MCP connection URLs are exact loopback HTTP MCP URLs without credentials query or fragment', ('guard:connection-url-loopback-mcp-no-extras', 'boundary:closed'), ('guard-broken:connection-url-loopback-mcp-no-extras', 'risk:connection-url-loopback-mcp-no-extras-boundary-broken')),
    'live-probe-loopback-port-safe-timeout': ('MCP liveness probes use a safe loopback port and a bounded 250ms connect timeout', ('guard:live-probe-loopback-port-safe-timeout', 'boundary:closed'), ('guard-broken:live-probe-loopback-port-safe-timeout', 'risk:live-probe-loopback-port-safe-timeout-boundary-broken')),
    'published-file-removal-same-dev-ino': ('MCP connection-file cleanup removes only the same device and inode that was published', ('guard:published-file-removal-same-dev-ino', 'boundary:closed'), ('guard-broken:published-file-removal-same-dev-ino', 'risk:published-file-removal-same-dev-ino-boundary-broken')),
    'live-connection-blocks-stale-retirement': ('a live stored MCP connection blocks retirement as another active instance', ('guard:live-connection-blocks-stale-retirement', 'boundary:closed'), ('guard-broken:live-connection-blocks-stale-retirement', 'risk:live-connection-blocks-stale-retirement-boundary-broken')),
    'startup-retires-before-token-generation': ('MCP startup retires or preserves the prior connection file before minting a new bearer token', ('guard:startup-retires-before-token-generation', 'boundary:closed'), ('guard-broken:startup-retires-before-token-generation', 'risk:startup-retires-before-token-generation-boundary-broken')),
    'exclusive-publish-then-identity-required': ('MCP connection publication is exclusive and must be re-identified before use', ('guard:exclusive-publish-then-identity-required', 'boundary:closed'), ('guard-broken:exclusive-publish-then-identity-required', 'risk:exclusive-publish-then-identity-required-boundary-broken')),
    'stop-close-connections-before-owned-unlink': ('MCP shutdown closes all connections before removing only the originally published file identity', ('guard:stop-close-connections-before-owned-unlink', 'boundary:closed'), ('guard-broken:stop-close-connections-before-owned-unlink', 'risk:stop-close-connections-before-owned-unlink-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model75[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 132A MCP preflight and connection boundary',
    )
